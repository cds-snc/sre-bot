"""Slack entry point of ``/sre incident summarize``: a catch-up summary only the invoker sees.

The handler parses its arguments, names the command's channel by its conversation
reference, makes one call to ``summarize_incident_conversation`` and renders the
outcome in the invoker's reply languages (decisions/languages.md); the command check,
the security guard, the history fetch, the window and the prompt are the service's.

A security incident is refused with a button, unless the organisation switched AI off for
them: then with no button, and a press of an older one is refused too. Its press (``incident.response.summarize_confirm``)
is the responder's consent to this one request: it replaces the refusal, button included,
with a working notice, then with the outcome of the same call made confirmed. Each message's
button summarizes once: the press claims the message (its channel and ``message_ts``) in the
conditional-write store, failing closed, so a repeat press (a double click, a press from another
client, a claim that cannot be read) is acked and sends nothing. The claim is completed with the
outcome shown, and released when the handler raises (decisions/reliability.md, Idempotency). The
button's value carries the window, the limit and the locale, read again as untrusted; the channel,
the message and the user are Slack's own.
"""

import asyncio
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog

from contracts.coordination import ClaimResult, ConditionalWriteStore
from contracts.operations import ErrorCode
from contracts.services import ServiceScopeOpener
from contracts.slack.models import Argument, ArgumentType, CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from features.incident.response import providers
from features.incident.response.entrypoints.scope import incident_scope, language_policy
from features.incident.response.entrypoints.slack_summary_views import (
    SUMMARY_CONFIRM_ACTION_ID,
    SUMMARY_DOMAIN,
    replacement_blocks,
    summary_confirm_response,
    summary_notice_response,
    summary_success_response,
    to_slack_mrkdwn,
)
from features.incident.response.service.summary import summarize_incident_conversation

logger = structlog.get_logger()

_SINCE_UNITS = {"m": 60, "h": 3600, "d": 86400}

# The catalogue key of each outcome a reply is worded for.
_NOTICES: Mapping[str, str] = {
    ErrorCode.EMPTY_HISTORY: "result.empty_history",
    ErrorCode.AI_WRITING_UNAVAILABLE: "result.unavailable",
    ErrorCode.NOT_AN_INCIDENT: "result.not_an_incident",
    ErrorCode.AMBIGUOUS_INCIDENT_CONVERSATION: "result.ambiguous",
    ErrorCode.INCIDENT_RECORD_UNREADABLE: "result.unreadable",
    ErrorCode.INCIDENT_LOOKUP_FAILED: "result.lookup_failed",
    ErrorCode.SECURITY_INCIDENT_AI_OFF: "result.security_off",
}

# The refusals a confirmation answers, by the catalogue key that asks for it.
_CONFIRMATIONS: Mapping[str, str] = {
    ErrorCode.SECURITY_CONFIRMATION_REQUIRED: "confirm.security",
    ErrorCode.SECURITY_FLAG_UNREADABLE: "confirm.unreadable",
}

# The command check's refusals, logged here.
_LOOKUP_REFUSALS = frozenset(
    {ErrorCode.NOT_AN_INCIDENT, ErrorCode.AMBIGUOUS_INCIDENT_CONVERSATION, ErrorCode.INCIDENT_RECORD_UNREADABLE}
)

# The service logs these where they happen.
_LOGGED_BY_SERVICE = frozenset(
    {ErrorCode.EMPTY_HISTORY, ErrorCode.INCIDENT_LOOKUP_FAILED, ErrorCode.SECURITY_INCIDENT_AI_OFF, *_CONFIRMATIONS}
)


@dataclass(frozen=True)
class _Request:
    """What was asked for: the window, the limit and the language, carried by the confirmation button."""

    since: timedelta | None
    limit: int | None
    locale: str | None

    def to_value(self) -> str:
        """Render the button's value, bounded whatever was typed: Slack refuses one over 2000 characters."""
        limit = _positive(self.limit)
        limit = None if limit is None else min(limit, providers.summary_policy().max_history_limit)
        since = None if self.since is None else int(self.since.total_seconds())
        return json.dumps({"since": since, "limit": limit, "locale": self.locale})

    @classmethod
    def from_value(cls, value: object) -> _Request:
        """Read a button's value; anything unreadable is the default."""
        try:
            parsed = json.loads(str(value))
        except ValueError:
            parsed = None
        fields = parsed if isinstance(parsed, dict) else {}
        locale = fields.get("locale")
        return cls(
            since=_look_back(_positive(fields.get("since"))),
            limit=_positive(fields.get("limit")),
            locale=locale if isinstance(locale, str) else None,
        )


def register_summary(registrar: SlackCommandRegistrar, scopes: ServiceScopeOpener) -> None:
    """Register ``summarize`` and its confirmation button; a fallback handler runs it without arguments instead of showing help."""

    def _dispatch_summarize(payload: CommandPayload, parsed_args: dict[str, Any]) -> CommandResponse:
        return handle_summarize_command(payload, parsed_args, scopes)

    def _dispatch_summarize_default(payload: CommandPayload) -> CommandResponse:
        return handle_summarize_command(payload, {}, scopes)

    def _press(ack: Callable[..., Any], body: dict[str, Any], respond: Callable[..., Any]) -> None:
        handle_summarize_confirm(ack, body, respond, scopes)

    registrar.register_command(
        command="summarize",
        handler=_dispatch_summarize,
        parent="sre.incident",
        description=("Summarize what has happened in this channel so far for someone joining the incident"),
        description_key=f"{SUMMARY_DOMAIN}.description",
        usage_hint="[--since 2h] [--limit 100]",
        examples=["", "--since 2h --limit 100"],
        example_keys=[f"{SUMMARY_DOMAIN}.examples.default", f"{SUMMARY_DOMAIN}.examples.since"],
        arguments=[
            Argument(
                name="--since",
                type=ArgumentType.STRING,
                required=False,
                description=("How far back to summarize, e.g. 30m, 2h, 1d (defaults to the start of the incident channel)"),
            ),
            Argument(
                name="--limit",
                type=ArgumentType.INTEGER,
                required=False,
                description="Maximum number of messages to include",
            ),
        ],
        fallback_handler=_dispatch_summarize_default,
    )
    registrar.register_block_action(SUMMARY_CONFIRM_ACTION_ID, _press)


def handle_summarize_command(
    payload: CommandPayload,
    parsed_args: dict[str, Any],
    scopes: ServiceScopeOpener,
) -> CommandResponse:
    """Handle ``/sre incident summarize`` and return a reply only the invoker sees.

    Args:
        payload: Command payload from the Slack platform provider.
        parsed_args: Parsed ``--since``/``--limit`` arguments (empty for the
            no-argument invocation). When ``--since`` is omitted the summary
            covers the whole incident, starting from channel creation.
        scopes: Opens the service scope the incident store is built in.

    Returns:
        The summary, the confirmation a security incident needs, or a notice saying why there is no summary.
    """
    request = _Request(
        since=_parse_since(parsed_args.get("--since")),
        limit=_parse_limit(parsed_args.get("--limit")),
        locale=payload.user_locale or None,
    )
    return _summarize(scopes, payload.channel_id or "", payload.user_id, request)


def handle_summarize_confirm(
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
    languages = language_policy(scopes).reply_languages(request.locale)
    log = logger.bind(command="incident_summarize", user_id=user_id, channel_id=channel_id)

    def replace(response: CommandResponse) -> None:
        respond(text=response.message, blocks=replacement_blocks(response), response_type="ephemeral", replace_original=True)

    if channel_id and not message_ts:
        log.warning("incident_summary_confirm_no_message")
        replace(summary_notice_response("result.error", languages))
        return
    if not channel_id:
        replace(_summarize(scopes, channel_id, user_id, request, security_confirmed=True))
        return
    key = summarize_confirm_claim_key(channel_id, message_ts)
    with scopes.create_scope() as services:
        claimed = asyncio.run(providers.claims(services.get(ConditionalWriteStore)).claim(key))
    token = claimed.claim_token
    if claimed.result is not ClaimResult.NEW or token is None:
        log.info("incident_summary_confirm_already_pressed", result=claimed.result.value)
        return
    try:
        replace(summary_notice_response("confirm.working", languages))
        replace(_summarize(scopes, channel_id, user_id, request, security_confirmed=True))
    except Exception:
        with scopes.create_scope() as services:
            asyncio.run(providers.claims(services.get(ConditionalWriteStore)).release(key, token))
        raise
    with scopes.create_scope() as services:
        asyncio.run(providers.claims(services.get(ConditionalWriteStore)).complete(key, {"pressed": True}, token))


def summarize_confirm_claim_key(channel_id: str, message_ts: str) -> str:
    """The claim of one confirmation message's button: the first press summarizes, a repeat does not."""
    return f"incident:summarize_confirm:{channel_id}:{message_ts}"


def _summarize(
    scopes: ServiceScopeOpener, channel_id: str, user_id: str, request: _Request, *, security_confirmed: bool = False
) -> CommandResponse:
    """Run the service on the channel and render its outcome."""
    languages = language_policy(scopes).reply_languages(request.locale)
    log = logger.bind(command="incident_summarize", user_id=user_id, channel_id=channel_id)
    if not channel_id:
        log.warning("incident_summary_no_channel")
        return summary_notice_response("result.not_an_incident", languages)

    with incident_scope(scopes, channel_id) as (incidents, conversation):
        result = asyncio.run(
            summarize_incident_conversation(
                incidents,
                providers.incident_transcript_reader(),
                providers.ai_writer(),
                providers.summary_policy(),
                conversation,
                user_id=user_id,
                at=datetime.now(UTC),
                since=request.since,
                limit=request.limit,
                security_confirmed=security_confirmed,
            )
        )

    if result.is_success:
        return summary_success_response(to_slack_mrkdwn(result.data or ""), languages)
    if result.error_code == ErrorCode.AI_WRITING_UNAVAILABLE:
        log.info("incident_summary_unavailable")
    elif result.error_code in _LOOKUP_REFUSALS:
        log.warning("incident_summary_refused", operation_status=result.status.value, error_code=result.error_code)
    elif result.error_code not in _LOGGED_BY_SERVICE:
        log.warning("incident_summary_service_error", status=result.status, error=result.message)
    code = result.error_code or ""
    if code in _CONFIRMATIONS:
        return summary_confirm_response(_CONFIRMATIONS[code], languages, request.to_value())
    return summary_notice_response(_NOTICES.get(code, "result.error"), languages)


def _parse_limit(raw: Any) -> int | None:
    """Coerce the ``--limit`` value into an integer; ``None`` when absent or unreadable."""
    if raw is None:
        return None
    try:
        return int(raw)
    except TypeError, ValueError:
        return None


def _parse_since(raw: Any) -> timedelta | None:
    """Convert ``--since`` into a duration.

    Returns ``None`` when ``--since`` is absent or invalid so the service
    defaults to the incident's start (channel creation time).
    """
    return _look_back(_parse_since_seconds(raw))


def _look_back(seconds: int | None) -> timedelta | None:
    """Return the duration; one reaching before the calendar starts is the whole incident, as if not given."""
    if seconds is None:
        return None
    try:
        since = timedelta(seconds=seconds)
        datetime.now(UTC) - since
    except OverflowError:
        return None
    return since


def _positive(value: object) -> int | None:
    """Return a positive whole number read from a button's value, else ``None``."""
    return value if type(value) is int and value > 0 else None


def _parse_since_seconds(raw: Any) -> int | None:
    """Parse a ``--since`` duration (e.g. ``30m``, ``2h``, ``1d``) into seconds.

    A bare number is treated as hours. Returns ``None`` for missing or invalid
    input so the service applies its default window.
    """
    if not raw:
        return None

    value = str(raw).strip().lower()
    unit = value[-1] if value else ""
    if unit in _SINCE_UNITS:
        number = value[:-1]
    else:
        unit = "h"
        number = value

    try:
        amount = int(number)
    except TypeError, ValueError:
        return None
    if amount <= 0:
        return None
    return amount * _SINCE_UNITS[unit]
