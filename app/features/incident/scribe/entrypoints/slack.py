"""Slack entry point for the incident scribe subdomain: the draft command.

Registers ``/sre incident draft`` as a child of ``sre.incident``. The
handler translates its arguments, makes one call to the platform-agnostic
``features.incident.scribe.service`` and renders the outcome ephemerally.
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
"""

import asyncio
from typing import Any

import structlog

from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.slack.models import Argument, ArgumentType, CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import ConversationReference, build_incident_store
from features.incident.scribe.entrypoints.slack_views import (
    DRAFT_DOMAIN,
    draft_error_response,
    draft_success_response,
    notify_working,
    render_error,
)
from features.incident.scribe.service import draft_incident_document_from_conversation

logger = structlog.get_logger()


def register(registrar: SlackCommandRegistrar) -> None:
    """Register the ``/sre incident draft`` subcommand.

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

    registrar.register_command(
        command="draft",
        handler=_dispatch_draft,
        parent="sre.incident",
        description=("Draft a filled-in copy of the incident document from this channel's history"),
        description_key=f"{DRAFT_DOMAIN}.description",
        usage_hint="[--limit 500]",
        examples=["", "--limit 200"],
        example_keys=[f"{DRAFT_DOMAIN}.examples.default", f"{DRAFT_DOMAIN}.examples.limit"],
        arguments=[
            Argument(
                name="--limit",
                type=ArgumentType.INTEGER,
                required=False,
                description="Maximum number of channel messages to draft from",
            ),
        ],
        fallback_handler=_dispatch_draft_default,
    )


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
    locale = payload.user_locale or "en-US"
    log = logger.bind(
        command="incident_draft",
        user_id=payload.user_id,
        channel_id=payload.channel_id,
    )

    if not payload.channel_id:
        log.warning("incident_draft_no_channel")
        return draft_error_response(locale)

    channel_id = payload.channel_id

    # Everything past the report lookup is slow -- fetching the channel, one AI
    # call, then several Google Docs round trips. Bolt has already acked, so
    # without this notice the invoker watches nothing happen for a minute. The
    # service calls it once the report is found, so a channel with no report
    # gets no notice.
    def _on_started() -> None:
        notify_working(reply, channel_id, payload, locale, log)

    with scopes.create_scope() as services:
        systems = services.get(ConfiguredSystems)
        incidents = build_incident_store(services.get(RecordStore), systems, get_incident_core_settings())
        tenant = systems.tenants()[WorkplaceSystem.SLACK]
        conversation = ConversationReference(system=WorkplaceSystem.SLACK, tenant=tenant, vendor_id=channel_id)
        result = asyncio.run(
            draft_incident_document_from_conversation(
                incidents,
                conversation,
                user_id=payload.user_id,
                limit=_parse_limit(parsed_args.get("--limit")),
                on_started=_on_started,
            )
        )

    if result.is_success:
        return draft_success_response(result.data, locale)
    return render_error(result.error_code, locale, log, result)


def _parse_limit(raw: Any) -> int | None:
    """Coerce the ``--limit`` value into an integer; ``None`` when absent or unreadable."""
    if raw is None:
        return None
    try:
        return int(raw)
    except TypeError, ValueError:
        return None
