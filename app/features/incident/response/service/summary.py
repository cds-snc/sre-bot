"""The catch-up summary of an incident conversation, for a responder joining it.

``summarize_incident_conversation`` resolves the incident (the command check), passes the
core security guard, reads the transcript of the record's conversation through the
incident core ``IncidentTranscriptReader`` and has the AI writing capability's
``AIWriter`` write the summary from it. It names no platform and returns an
``OperationResult``, so any entry point can render it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

import structlog

from capabilities.ai_writing.api import AIWriter
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentStore,
    IncidentTranscriptReader,
    TranscriptMessage,
    check_security_confirmation,
    find_incident_for_conversation,
    format_incident_time,
    render_transcript,
)
from features.incident.response.service.prompt import CONTENT_INSTRUCTIONS, FORMAT_INSTRUCTIONS

logger = structlog.get_logger()

_SECURITY_ACTION = "summarize"


class SummaryStop(StrEnum):
    """Which read failed before the conversation was read; an error result's data, since the code is the store's."""

    INCIDENT_LOOKUP = "incident_lookup"
    SECURITY_FLAG = "security_flag"


@dataclass(frozen=True)
class SummaryPolicy:
    """How much history one summary reads, the zone its times are in and its completion budget.

    Attributes:
        history_limit: Messages read when no limit is asked for.
        max_history_limit: Most messages read, whatever is asked for.
        default_since: How far back it reads when the conversation's start is unknown.
        time_zone: IANA name of the zone transcript times are rendered in.
        max_output_tokens: Completion budget of one summary.
    """

    history_limit: int
    max_history_limit: int
    default_since: timedelta
    time_zone: str
    max_output_tokens: int


async def summarize_incident_conversation(
    incidents: IncidentStore,
    reader: IncidentTranscriptReader,
    ai_writer: AIWriter,
    policy: SummaryPolicy,
    conversation: ConversationReference,
    *,
    user_id: str,
    at: datetime,
    since: timedelta | None = None,
    limit: int | None = None,
    security_confirmed: bool = False,
) -> OperationResult[str]:
    """Summarize what has been said in an incident's conversation.

    Args:
        incidents: Resolves the incident and reads its security flag.
        reader: Reads the conversation's start and transcript.
        ai_writer: Writes the summary.
        policy: The history bounds, the zone and the completion budget.
        conversation: The conversation the request came from; the one read is the record's.
        user_id: Platform user id of the responder asking.
        at: The current time, timezone-aware.
        since: How far back to read. When omitted the summary covers the whole
            incident, from the conversation's start, falling back to the
            policy's default window when the start is unknown.
        limit: Maximum number of messages to read. Missing or not positive
            means the policy's default; either is capped at the policy's maximum.
        security_confirmed: The responder confirmed sending this security
            incident to the model; the flag is then not read.

    Returns:
        The summary text. Otherwise a permanent error with ``AI_WRITING_UNAVAILABLE``
        (nothing is looked up), the command check's classified refusal,
        ``SECURITY_CONFIRMATION_REQUIRED`` (no conversation is read), ``EMPTY_HISTORY``
        when the incident has no conversation, nothing was read or the read failed, or
        the writer's classified error. A failed incident lookup and an unreadable security
        flag are named by the error's data, a ``SummaryStop``.
    """
    if not ai_writer.is_available():
        return OperationResult.permanent_error(
            message="AI writing is not configured", error_code=ErrorCode.AI_WRITING_UNAVAILABLE
        )
    found = await find_incident_for_conversation(incidents, conversation)
    if not found.is_success or found.data is None:
        return OperationResult.error(
            found.status,
            message=found.message or "the incident could not be resolved",
            error_code=found.error_code,
            retry_after=found.retry_after,
            data=SummaryStop.INCIDENT_LOOKUP,
        )
    incident = found.data
    log = logger.bind(operation="summarize_transcript", incident_id=incident.id)
    refusal = await _security_refusal(incidents, incident, log, user_id=user_id, confirmed=security_confirmed)
    if refusal is not None:
        return refusal
    messages = await _read_messages(reader, incident.conversation, since, limit, policy, at)
    log = log.bind(message_count=len(messages))
    if not messages:
        log.info("incident_summary_empty_history")
        return OperationResult.permanent_error(message="No channel history to summarize", error_code=ErrorCode.EMPTY_HISTORY)

    result = await ai_writer.write(
        _source(messages, policy.time_zone, at),
        instructions=f"{CONTENT_INSTRUCTIONS}\n\n{FORMAT_INSTRUCTIONS}",
        max_output_tokens=policy.max_output_tokens,
    )
    if result.is_success:
        log.info("incident_summary_generated")
    else:
        log.warning("incident_summary_failed", status=result.status, error=result.message)
    return result


async def _security_refusal(
    incidents: IncidentStore, incident: Incident, log: structlog.stdlib.BoundLogger, *, user_id: str, confirmed: bool
) -> OperationResult[str] | None:
    """Return a refusal unless the core security check lets this incident reach the model.

    A security incident and an unreadable flag refuse with one code; the read error is
    logged, never returned.
    """
    check = await check_security_confirmation(
        incidents, incident.id, confirmed=confirmed, user_id=user_id, action=_SECURITY_ACTION
    )
    if check.allowed:
        return None
    code = ErrorCode.SECURITY_CONFIRMATION_REQUIRED
    if check.failed_read is None:
        log.info("incident_summary_security_confirmation_required", error_code=code)
    else:
        log.warning(
            "incident_summary_security_flag_unreadable",
            status=check.failed_read.status,
            read_error_code=check.failed_read.error_code,
            error_code=code,
        )
    return OperationResult.error(
        OperationStatus.PERMANENT_ERROR,
        message="Summarizing this incident needs the responder's security confirmation",
        error_code=code,
        data=None if check.failed_read is None else SummaryStop.SECURITY_FLAG,
    )


async def _read_messages(
    reader: IncidentTranscriptReader,
    conversation: ConversationReference | None,
    since: timedelta | None,
    limit: int | None,
    policy: SummaryPolicy,
    at: datetime,
) -> Sequence[TranscriptMessage]:
    """Read the window; an incident without a conversation, or a failed read, is an empty history."""
    if conversation is None:
        return ()
    read = await reader.read_transcript(
        conversation,
        since=await _window_start(reader, conversation, since, policy, at),
        limit=_bounded_limit(limit, policy),
        exclude_own_and_system_messages=True,
    )
    return read.data if read.is_success and read.data is not None else ()


def _source(messages: Sequence[TranscriptMessage], time_zone: str, at: datetime) -> str:
    """Render the current time, then the messages as time-stamped lines in the given order.

    The current time and the per-line times let the model tell what is current
    from what a later message superseded.
    """
    transcript = render_transcript(messages, time_zone=time_zone)
    return f"Current time: {format_incident_time(at, time_zone)}\n\nIncident channel transcript:\n{transcript}"


def _bounded_limit(limit: int | None, policy: SummaryPolicy) -> int:
    """Turn the requested limit, or the default, into a message count no larger than the maximum."""
    wanted = policy.history_limit if limit is None or limit <= 0 else limit
    return min(wanted, policy.max_history_limit)


async def _window_start(
    reader: IncidentTranscriptReader,
    conversation: ConversationReference,
    since: timedelta | None,
    policy: SummaryPolicy,
    at: datetime,
) -> datetime:
    """Return the start of the window to summarize.

    An explicit ``since`` is measured from ``at``. Without one the window starts
    when the conversation did, and falls back to the policy's default window
    when the reader cannot say or the lookup fails.
    """
    if since is not None:
        return at - since
    started = await reader.conversation_started_at(conversation)
    if started.is_success and started.data is not None:
        return started.data
    return at - policy.default_since
