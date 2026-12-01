"""The catch-up summary of an incident conversation, for a responder joining it.

``summarize_incident_conversation`` reads the conversation's transcript through the
incident core ``IncidentTranscriptReader`` and has the AI writing capability's
``AIWriter`` write the summary from it. It names no platform and returns an
``OperationResult``, so any entry point can render it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import structlog

from capabilities.ai_writing.api import AIWriter
from contracts.operations import ErrorCode, OperationResult
from features.incident.core.api import ConversationReference, IncidentTranscriptReader, TranscriptMessage
from features.incident.response.service.prompt import CONTENT_INSTRUCTIONS, FORMAT_INSTRUCTIONS

logger = structlog.get_logger()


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
    reader: IncidentTranscriptReader,
    ai_writer: AIWriter,
    policy: SummaryPolicy,
    conversation: ConversationReference,
    *,
    at: datetime,
    since: timedelta | None = None,
    limit: int | None = None,
) -> OperationResult[str]:
    """Summarize what has been said in an incident conversation.

    Args:
        reader: Reads the conversation's start and transcript.
        ai_writer: Writes the summary.
        policy: The history bounds, the zone and the completion budget.
        conversation: The incident conversation to summarize.
        at: The current time, timezone-aware.
        since: How far back to read. When omitted the summary covers the whole
            incident, from the conversation's start, falling back to the
            policy's default window when the start is unknown.
        limit: Maximum number of messages to read. Missing or not positive
            means the policy's default; either is capped at the policy's maximum.

    Returns:
        The summary text, a permanent error with ``AI_WRITING_UNAVAILABLE`` (nothing
        is read) or with ``EMPTY_HISTORY`` when nothing was read or the read failed,
        or the writer's classified error.
    """
    if not ai_writer.is_available():
        return OperationResult.permanent_error(
            message="AI writing is not configured", error_code=ErrorCode.AI_WRITING_UNAVAILABLE
        )
    read = await reader.read_transcript(
        conversation,
        since=await _window_start(reader, conversation, since, policy, at),
        limit=_bounded_limit(limit, policy),
        exclude_own_and_system_messages=True,
    )
    # A failed read is answered as an empty history.
    messages = read.data if read.is_success and read.data is not None else ()
    log = logger.bind(operation="summarize_transcript", message_count=len(messages))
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


def _source(messages: Sequence[TranscriptMessage], time_zone: str, at: datetime) -> str:
    """Render the current time, then the messages as time-stamped lines in the given order.

    The current time and the per-line times let the model tell what is current
    from what a later message superseded.
    """
    transcript = "\n".join(_transcript_line(message, time_zone) for message in messages)
    return f"Current time: {_format_time(at, time_zone)}\n\nIncident channel transcript:\n{transcript}"


# TODO(TASK-145.9.4): the transcript rendering below moves into core, shared with comms.
def _transcript_line(message: TranscriptMessage, time_zone: str) -> str:
    """Render one transcript line, prefixed with its time when known."""
    timestamp = _format_time(message.posted_at, time_zone)
    if timestamp:
        return f"[{timestamp}] {message.author}: {message.text}"
    return f"{message.author}: {message.text}"


def _format_time(moment: datetime | None, time_zone: str) -> str:
    """Format a time as ``YYYY-MM-DD HH:MM ZZZ`` in ``time_zone``; empty for a message without a time."""
    if moment is None:
        return ""
    return moment.astimezone(ZoneInfo(time_zone)).strftime("%Y-%m-%d %H:%M %Z")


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
