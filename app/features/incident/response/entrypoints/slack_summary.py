"""Slack entry point of ``/sre incident summarize``: a catch-up summary only the invoker sees.

The handler parses its arguments, names the command's channel by its conversation
reference, makes one call to ``summarize_incident_conversation`` and renders the
outcome; the history fetch, the window and the prompt are the service's.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog

from contracts.operations import ErrorCode
from contracts.services import ServiceScopeOpener
from contracts.slack.models import Argument, ArgumentType, CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from features.incident.response import providers
from features.incident.response.entrypoints.scope import incident_scope
from features.incident.response.entrypoints.slack_summary_views import (
    SUMMARY_DOMAIN,
    summary_empty_response,
    summary_error_response,
    summary_success_response,
    summary_unavailable_response,
    to_slack_mrkdwn,
)
from features.incident.response.service.summary import summarize_incident_conversation

logger = structlog.get_logger()

_SINCE_UNITS = {"m": 60, "h": 3600, "d": 86400}


def register_summary(registrar: SlackCommandRegistrar, scopes: ServiceScopeOpener) -> None:
    """Register ``summarize``; a fallback handler runs it without arguments instead of showing help."""

    def _dispatch_summarize(payload: CommandPayload, parsed_args: dict[str, Any]) -> CommandResponse:
        return handle_summarize_command(payload, parsed_args, scopes)

    def _dispatch_summarize_default(payload: CommandPayload) -> CommandResponse:
        return handle_summarize_command(payload, {}, scopes)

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
        scopes: Opens the service scope the configured Slack tenant is read in,
            to name the command's channel by its conversation reference.

    Returns:
        The summary, an empty-history or unavailable notice, or a generic error message.
    """
    locale = payload.user_locale or "en-US"
    log = logger.bind(command="incident_summarize", user_id=payload.user_id, channel_id=payload.channel_id)

    if not payload.channel_id:
        log.warning("incident_summary_no_channel")
        return summary_error_response(locale)

    with incident_scope(scopes, payload.channel_id) as (_, conversation):
        result = asyncio.run(
            summarize_incident_conversation(
                providers.incident_transcript_reader(),
                providers.ai_writer(),
                providers.summary_policy(),
                conversation,
                at=datetime.now(UTC),
                since=_parse_since(parsed_args.get("--since")),
                limit=_parse_limit(parsed_args.get("--limit")),
            )
        )

    if result.is_success:
        return summary_success_response(to_slack_mrkdwn(result.data or ""), locale)
    if result.error_code == ErrorCode.EMPTY_HISTORY:
        return summary_empty_response(locale)
    if result.error_code == ErrorCode.AI_WRITING_UNAVAILABLE:
        log.info("incident_summary_unavailable")
        return summary_unavailable_response(locale)
    log.warning("incident_summary_service_error", status=result.status, error=result.message)
    return summary_error_response(locale)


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
    seconds = _parse_since_seconds(raw)
    if seconds is None:
        return None
    return timedelta(seconds=seconds)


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
