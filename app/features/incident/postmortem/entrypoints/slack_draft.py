"""Slack entry point for the report draft: the draft command and its security confirmation.

Registers ``/sre incident draft`` as a child of ``sre.incident``. The
handler translates its arguments, makes one call to the platform-agnostic
``features.incident.postmortem.service.report`` and renders the outcome ephemerally.
Wording and views come from ``entrypoints/slack_views.py``, the only module
that translates.

The handler opens one service scope, builds the ``IncidentStore`` there
from the resolved ``RecordStore`` and the configured systems, builds the
channel's ``ConversationReference`` under the configured Slack tenant (present:
the plugin requires ``slack.tenant``), and calls the service inside the scope.
The service resolves the channel's incident, reads its report and the channel's
transcript, answers each heading's template instructions from it and writes the
result into a new draft document. The in-request progress notice goes through
the registrar's reply interface, posted when the service signals that the
report was found and the slow work is starting.

A security incident, or one whose flag cannot be read, is refused with a button,
unless the organisation switched AI off for them: then with no button, and a press
of an older one is refused too. Its press (``incident.postmortem.draft_confirm``) is
the responder's consent to this one request: it replaces the refusal, button
included, with the working notice, then with the outcome of the same call made
confirmed. Each message's button drafts once: the press claims the message
(its channel and ``message_ts``) in the conditional-write store, and a press
that finds the claim taken (a double click, a retry from another client, a claim
that cannot be read) is acked and does nothing, leaving the first press's
messages; a press naming no message is refused. The claim is completed with the
outcome shown, and released when the handler raises (decisions/reliability.md,
Idempotency). The button's value carries the
limit and the locale, read again as untrusted; the channel, the message and the
user are Slack's own.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import structlog

from contracts.coordination import ClaimResult, ConditionalWriteStore
from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.slack.models import Argument, ArgumentType, CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import ConversationReference, build_incident_store
from features.incident.postmortem import providers
from features.incident.postmortem.entrypoints.slack_draft_views import (
    CONFIRMATION_KEYS,
    DRAFT_CONFIRM_ACTION_ID,
    DRAFT_DOMAIN,
    draft_confirm_response,
    draft_error_response,
    draft_success_response,
    draft_working_response,
    notify_working,
    render_error,
    replacement_blocks,
)
from features.incident.postmortem.service.report import draft_incident_document_from_conversation
from features.incident.postmortem.settings import get_incident_postmortem_settings

logger = structlog.get_logger()

_DEFAULT_LOCALE = "en-US"


@dataclass(frozen=True)
class _Request:
    """What was asked for: the limit and the language, carried by the confirmation button."""

    limit: int | None
    locale: str

    def to_value(self) -> str:
        """Render the button's value, bounded whatever was typed: Slack refuses one over 2000 characters."""
        limit = _positive(self.limit)
        limit = None if limit is None else min(limit, get_incident_postmortem_settings().draft_max_history_limit)
        return json.dumps({"limit": limit, "locale": self.locale[:35]})

    @classmethod
    def from_value(cls, value: object) -> _Request:
        """Read a button's value; anything unreadable is the default."""
        try:
            parsed = json.loads(str(value))
        except ValueError:
            parsed = None
        fields = parsed if isinstance(parsed, dict) else {}
        locale = fields.get("locale")
        return cls(limit=_positive(fields.get("limit")), locale=locale if isinstance(locale, str) else _DEFAULT_LOCALE)


def register(registrar: SlackCommandRegistrar) -> None:
    """Register the ``/sre incident draft`` subcommand and its confirmation button.

    It works with no arguments (the whole incident history) as well as with its
    option; a ``fallback_handler`` handles the no-argument invocation so the
    runtime does not show help instead of running.

    Args:
        registrar: Slack command registrar.
    """

    scopes = registrar.service_scopes

    def _dispatch_draft(payload: CommandPayload, parsed_args: dict[str, Any]) -> CommandResponse:
        return handle_draft_command(payload, parsed_args, registrar.reply, scopes)

    def _dispatch_draft_default(payload: CommandPayload) -> CommandResponse:
        return handle_draft_command(payload, {}, registrar.reply, scopes)

    def _press(ack: Callable[..., Any], body: dict[str, Any], respond: Callable[..., Any]) -> None:
        handle_draft_confirm(ack, body, respond, scopes)

    registrar.register_command(
        command="draft",
        handler=_dispatch_draft,
        parent="sre.incident",
        description_key=f"{DRAFT_DOMAIN}.description",
        usage_hint="[--limit 500]",
        examples=["", "--limit 200"],
        example_keys=[f"{DRAFT_DOMAIN}.examples.default", f"{DRAFT_DOMAIN}.examples.limit"],
        arguments=[
            Argument(
                name="--limit",
                type=ArgumentType.INTEGER,
                required=False,
                description_key=f"{DRAFT_DOMAIN}.argument.limit",
            ),
        ],
        fallback_handler=_dispatch_draft_default,
    )
    registrar.register_block_action(DRAFT_CONFIRM_ACTION_ID, _press)


def handle_draft_command(
    payload: CommandPayload,
    parsed_args: dict[str, Any],
    reply: SlackReplySender,
    scopes: ServiceScopeOpener,
) -> CommandResponse:
    """Handle ``/sre incident draft`` and report the outcome ephemerally.

    Follows the five-step handler discipline: parse (framework) -> typed
    values -> one service call -> ``OperationResult`` -> render. All responses
    are ephemeral so only the invoking responder sees them; the drafted content
    lands in a new document.

    Args:
        payload: Command payload from the Slack platform provider.
        parsed_args: Parsed ``--limit`` argument (empty for the no-argument
            invocation). History always starts at the channel's creation so the
            draft covers the whole incident.
        reply: Interface used to post the progress notice.
        scopes: Opens the service scope the incident store is built in.

    Returns:
        An ephemeral ``CommandResponse`` linking the new draft document, or a
        localized notice/error message.
    """
    request = _Request(limit=_parse_limit(parsed_args.get("--limit")), locale=payload.user_locale or _DEFAULT_LOCALE)
    channel_id = payload.channel_id or ""

    # Everything past the report lookup is slow -- fetching the channel, one AI
    # call, then several Google Docs round trips. Bolt has already acked, so
    # without this notice the invoker watches nothing happen for a minute. The
    # service calls it once the report is found, so a channel with no report
    # gets no notice.
    def _on_started(log: structlog.stdlib.BoundLogger) -> None:
        notify_working(reply, channel_id, payload, request.locale, log)

    return _draft(scopes, channel_id, payload.user_id, request, on_started=_on_started)


def handle_draft_confirm(
    ack: Callable[..., Any], body: dict[str, Any], respond: Callable[..., Any], scopes: ServiceScopeOpener
) -> None:
    """Handle a press of the confirmation button: ack, show it is working, then show the outcome in its place.

    Args:
        ack: Bolt ack callable, called first.
        body: The ``block_actions`` payload; carries the channel, the presser and the button's value.
        respond: Bolt ``response_url`` sender; each message replaces the private one holding the button.
        scopes: Opens the service scope the incident store is built in.
    """
    ack()
    channel_id = str((body.get("channel") or {}).get("id", ""))
    user_id = str((body.get("user") or {}).get("id", ""))
    message_ts = str((body.get("container") or {}).get("message_ts") or "")
    actions = body.get("actions") or [{}]
    request = _Request.from_value(actions[0].get("value"))
    log = logger.bind(command="incident_draft", user_id=user_id, channel_id=channel_id)

    def replace(response: CommandResponse) -> None:
        respond(text=response.message, blocks=replacement_blocks(response), response_type="ephemeral", replace_original=True)

    if not channel_id or not message_ts:
        log.warning("incident_draft_confirm_no_message")
        replace(draft_error_response(request.locale))
        return
    key = draft_confirm_claim_key(channel_id, message_ts)
    with scopes.create_scope() as services:
        claimed = providers.press_claims(services.get(ConditionalWriteStore)).claim(key)
    token = claimed.claim_token
    if claimed.result is not ClaimResult.NEW or token is None:
        log.info("incident_draft_confirm_already_pressed", result=claimed.result.value)
        return
    try:
        replace(draft_working_response(request.locale))
        replace(_draft(scopes, channel_id, user_id, request, security_confirmed=True))
    except Exception:
        with scopes.create_scope() as services:
            providers.press_claims(services.get(ConditionalWriteStore)).release(key, token)
        raise
    with scopes.create_scope() as services:
        providers.press_claims(services.get(ConditionalWriteStore)).complete(key, {"pressed": True}, token)


def draft_confirm_claim_key(channel_id: str, message_ts: str) -> str:
    """The claim of one confirmation message's button: the first press drafts, a repeat does not."""
    return f"incident:draft_confirm:{channel_id}:{message_ts}"


def _draft(
    scopes: ServiceScopeOpener,
    channel_id: str,
    user_id: str,
    request: _Request,
    *,
    on_started: Callable[[structlog.stdlib.BoundLogger], None] | None = None,
    security_confirmed: bool = False,
) -> CommandResponse:
    """Run the service on the channel and render its outcome."""
    log = logger.bind(command="incident_draft", user_id=user_id, channel_id=channel_id)
    if not channel_id:
        log.warning("incident_draft_no_channel")
        return draft_error_response(request.locale)

    with scopes.create_scope() as services:
        systems = services.get(ConfiguredSystems)
        incidents = build_incident_store(services.get(RecordStore), systems, get_incident_core_settings())
        tenant = systems.tenants()[WorkplaceSystem.SLACK]
        conversation = ConversationReference(system=WorkplaceSystem.SLACK, tenant=tenant, vendor_id=channel_id)
        result = asyncio.run(
            draft_incident_document_from_conversation(
                incidents,
                conversation,
                user_id=user_id,
                limit=request.limit,
                on_started=None if on_started is None else lambda: on_started(log),
                security_confirmed=security_confirmed,
            )
        )

    if result.is_success:
        return draft_success_response(result.data, request.locale)
    key = CONFIRMATION_KEYS.get(result.error_code or "")
    if key is not None:
        return draft_confirm_response(key, request.locale, request.to_value())
    return render_error(result.error_code, request.locale, log, result)


def _parse_limit(raw: Any) -> int | None:
    """Coerce the ``--limit`` value into an integer; ``None`` when absent or unreadable."""
    if raw is None:
        return None
    try:
        return int(raw)
    except TypeError, ValueError:
        return None


def _positive(value: object) -> int | None:
    """Return ``value`` when it is a positive integer (not a bool), else ``None``."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None
