"""The stale nudge: one notice a day in the conversation of each open incident nobody posts in.

Candidates are the open records, not conversations by name: an incident declared more than
``stale_after`` ago whose conversation the bot can join and where no person posted within
``stale_after``. An unread activity is a failure, never silence. Each post is claimed first
under the incident and the UTC date (decisions/reliability.md): the lease only avoids a
second run, the claim stops its posts for as long as the coordination store keeps a
completed claim. A post that may have landed keeps its claim and a refused one frees it.

One incident's failure never stops the run; a failed listing raises, for the scheduler's
error boundary.
"""

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import structlog

from contracts.coordination import ClaimResult
from contracts.languages import MultilingualText
from contracts.operations import OperationResult, OperationStatus
from contracts.operations.codes import ErrorCode
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentConversation,
    IncidentStore,
    IncidentTranscriptReader,
)
from features.incident.response.interfaces import Claims, ResponseEventSink

logger = structlog.get_logger()

NOTICE_POSTED_EVENT = "sent_stale_channel_notification"


class OpenIncidentsUnreadableError(Exception):
    """The open incidents could not be listed, so the run nudged nobody."""


class NudgeOutcome(StrEnum):
    """What one run did about one open incident.

    RECENT: declared within the window. ACTIVE: a person posted in it. SKIPPED: no
    conversation, or one the bot cannot join. ALREADY_NOTIFIED: the day's notice is
    claimed, or whether it is cannot be told. FAILED: a step failed.
    """

    POSTED = "posted"
    RECENT = "recent"
    ACTIVE = "active"
    SKIPPED = "skipped"
    ALREADY_NOTIFIED = "already_notified"
    FAILED = "failed"


@dataclass(frozen=True)
class NudgeNotice:
    """The notice as the platform shows it, rendered by the caller."""

    text: MultilingualText
    blocks: tuple[Mapping[str, object], ...]


@dataclass(frozen=True)
class NudgePorts:
    """The ports a run reads and writes through."""

    incidents: IncidentStore
    conversations: IncidentConversation
    transcripts: IncidentTranscriptReader
    claims: Claims
    events: ResponseEventSink


_NOT_JOINABLE = frozenset({ErrorCode.CONVERSATION_NOT_WRITABLE, ErrorCode.UNSUPPORTED_OPERATION})


async def nudge_stale_incidents(
    ports: NudgePorts,
    notice: Callable[[ConversationReference], NudgeNotice],
    *,
    at: datetime,
    stale_after: timedelta,
) -> Mapping[NudgeOutcome, int]:
    """Post ``notice`` in each stale incident's conversation; return how many incidents ended each way.

    Raises:
        OpenIncidentsUnreadableError: The open incidents could not be listed.
    """
    listed = await ports.incidents.list_open()
    if not listed.is_success:
        raise OpenIncidentsUnreadableError(f"open incidents not listed: {listed.status.value} {listed.error_code}")
    counts: Counter[NudgeOutcome] = Counter()
    for incident in listed.data or ():
        try:
            outcome = await _nudge(ports, incident, notice, at, at - stale_after)
        except Exception as exc:  # One incident's failure must not stop the others.
            logger.error("incident_stale_nudge_failed", incident_id=incident.id, exc_info=exc)
            outcome = NudgeOutcome.FAILED
        counts[outcome] += 1
    logger.info("incident_stale_nudge_completed", **{outcome.value: count for outcome, count in counts.items()})
    return counts


async def _nudge(
    ports: NudgePorts,
    incident: Incident,
    notice: Callable[[ConversationReference], NudgeNotice],
    at: datetime,
    since: datetime,
) -> NudgeOutcome:
    conversation = incident.conversation
    if conversation is None:
        return NudgeOutcome.SKIPPED
    if incident.declared_at > since:
        return NudgeOutcome.RECENT
    joined = await ports.conversations.join(conversation)
    if not joined.is_success:
        return NudgeOutcome.SKIPPED if joined.error_code in _NOT_JOINABLE else _failed("join", incident, joined)
    active = await ports.transcripts.people_posted_since(conversation, since)
    if not active.is_success:
        return _failed("activity", incident, active)
    if active.data:
        return NudgeOutcome.ACTIVE

    # Rendered before the claim, so a notice that cannot be rendered leaves no claim behind.
    rendered = notice(conversation)
    key = f"incident.response:stale_nudge:{incident.id}:{at.astimezone(UTC).date().isoformat()}"
    claimed = await ports.claims.claim(key)
    if claimed.result is not ClaimResult.NEW or claimed.claim_token is None:
        return NudgeOutcome.ALREADY_NOTIFIED
    may_have_landed = True
    try:
        posted = await ports.conversations.post(conversation, rendered.text, blocks=rendered.blocks)
        may_have_landed = posted.is_success or posted.status is OperationStatus.TRANSIENT_ERROR
    finally:
        if may_have_landed:
            await ports.claims.complete(key, {}, claimed.claim_token)
        else:
            await ports.claims.release(key, claimed.claim_token)
    if not posted.is_success:
        return _failed("post", incident, posted)
    await ports.events.send(NOTICE_POSTED_EVENT, {"incident_id": incident.id, "conversation_id": conversation.vendor_id})
    return NudgeOutcome.POSTED


def _failed[T](step: str, incident: Incident, result: OperationResult[T]) -> NudgeOutcome:
    logger.warning(
        "incident_stale_nudge_step_failed",
        step=step,
        incident_id=incident.id,
        operation_status=result.status.value,
        error_code=result.error_code,
    )
    return NudgeOutcome.FAILED
