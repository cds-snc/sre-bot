"""Timeline capture: save one message to its incident's timeline, or take it out again.

``capture_message`` and ``remove_message`` serve the floppy-disk reaction. The record is
the commit point (decisions/incident-management.md, Writes that fan out): a failed record
write stops and is reported, and the report's timeline follows it, its failure reported
and never rolled back. An incident without a report is complete, so its report write is
skipped, not failed.

A platform may deliver one event twice, and a late second delivery of a capture must not
bring back an entry removed since: each run claims its event id (decisions/reliability.md),
completes the claim when the run ends and frees it when the run fails or raises, so that
event can run again. Nothing is claimed for a conversation that is not an incident's.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import structlog

from contracts.coordination import ClaimResult
from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentReport,
    IncidentStore,
    IncidentTranscriptReader,
    MessageReference,
    TimelineEntry,
    TimelineStore,
    captured_entry_id,
    find_incident_for_conversation,
)
from features.incident.response.interfaces import Claims

logger = structlog.get_logger()


class CaptureOutcome(StrEnum):
    """How one capture or removal ended.

    DONE: the record and the report hold the change. IGNORED: not an incident, or this
    delivery already ran or is running. REPORT_SKIPPED: the record holds the change and the
    incident has no report. LOOKUP_FAILED: whether the conversation is an incident is not
    known. UNCONFIRMED: a step timed out, so the change may have landed. FAILED: refused.
    """

    DONE = "done"
    IGNORED = "ignored"
    REPORT_SKIPPED = "report_skipped"
    LOOKUP_FAILED = "lookup_failed"
    UNCONFIRMED = "unconfirmed"
    FAILED = "failed"


@dataclass(frozen=True)
class CaptureResult:
    """The outcome, with the message's link when it was read."""

    outcome: CaptureOutcome
    link: str = ""


@dataclass(frozen=True)
class CapturePorts:
    """The ports a capture reads and writes through."""

    incidents: IncidentStore
    timeline: TimelineStore
    reports: IncidentReport
    transcripts: IncidentTranscriptReader
    claims: Claims


_IGNORED = CaptureResult(CaptureOutcome.IGNORED)
_COMPLETE = frozenset({CaptureOutcome.DONE, CaptureOutcome.REPORT_SKIPPED})
# These lookup failures are met only on a conversation that is an incident's.
_KNOWN_INCIDENT = frozenset({ErrorCode.AMBIGUOUS_INCIDENT_CONVERSATION, ErrorCode.INCIDENT_RECORD_UNREADABLE})


async def capture_message(
    ports: CapturePorts, conversation: ConversationReference, message_id: str, *, event_id: str
) -> CaptureResult:
    """Save the conversation's message ``message_id`` to its incident's timeline.

    Args:
        ports: The stores, the report, the message reader and the claims.
        conversation: The conversation the message is in.
        message_id: The message's platform id.
        event_id: The platform's id of the event asking for it, the same on a redelivery.
    """

    async def save(incident: Incident) -> CaptureResult:
        read = await ports.transcripts.read_message(conversation, message_id)
        if not read.is_success or read.data is None:
            link = await ports.transcripts.read_permalink(conversation, message_id)
            return CaptureResult(_failure(read), link.data or "")
        message = read.data
        link_text = message.reference.url or ""
        entry = TimelineEntry(
            incident_id=incident.id,
            entry_id=captured_entry_id(message.reference),
            posted_at=message.posted_at,
            author=message.author,
            # An entry needs text, and a message may hold none (a file without a link): its link stands for it.
            text=message.text if message.text.strip() else link_text,
            source_message=message.reference,
        )
        recorded = await ports.timeline.append(entry)
        if not recorded.is_success:
            return CaptureResult(_failure(recorded), link_text)
        if incident.report is None:
            return CaptureResult(CaptureOutcome.REPORT_SKIPPED, link_text)
        return _reported(await ports.reports.append_timeline_entry(incident.report, entry), link_text)

    return await _run(ports, conversation, event_id, "save", save)


async def remove_message(
    ports: CapturePorts, conversation: ConversationReference, message_id: str, posted_at: datetime, *, event_id: str
) -> CaptureResult:
    """Take the message out of its incident's timeline; a message that is not in it is a success.

    Args:
        ports: The stores, the report, the message reader and the claims.
        conversation: The conversation the message is in.
        message_id: The message's platform id.
        posted_at: When it was posted, as its capture recorded it; the message is not read, so it may be deleted.
        event_id: The platform's id of the event asking for it, the same on a redelivery.
    """

    async def remove(incident: Incident) -> CaptureResult:
        permalink = await ports.transcripts.read_permalink(conversation, message_id)
        link = permalink.data or ""
        message = MessageReference(
            system=conversation.system,
            tenant=conversation.tenant,
            conversation_id=conversation.vendor_id,
            message_id=message_id,
            url=link or None,
        )
        removed = await ports.timeline.remove(incident.id, posted_at=posted_at, entry_id=captured_entry_id(message))
        if not removed.is_success:
            return CaptureResult(_failure(removed), link)
        if incident.report is None:
            return CaptureResult(CaptureOutcome.REPORT_SKIPPED, link)
        if not permalink.is_success:
            return CaptureResult(_failure(permalink))
        return _reported(await ports.reports.remove_timeline_entry(incident.report, message), link)

    return await _run(ports, conversation, event_id, "remove", remove)


async def _run(
    ports: CapturePorts,
    conversation: ConversationReference,
    event_id: str,
    action: str,
    work: Callable[[Incident], Awaitable[CaptureResult]],
) -> CaptureResult:
    """Find the incident, claim the event, run ``work`` and settle the claim."""
    log = logger.bind(action=action, conversation_id=conversation.vendor_id, event_id=event_id)
    found = await find_incident_for_conversation(ports.incidents, conversation)
    if not found.is_success or found.data is None:
        if found.error_code == ErrorCode.NOT_AN_INCIDENT:
            return _IGNORED
        log.warning("incident_capture_lookup_failed", operation_status=found.status.value, error_code=found.error_code)
        known = found.error_code in _KNOWN_INCIDENT
        return CaptureResult(CaptureOutcome.FAILED if known else CaptureOutcome.LOOKUP_FAILED)

    key = f"incident.response:timeline_capture:{event_id}"
    claimed = await ports.claims.claim(key)
    if claimed.result is not ClaimResult.NEW or claimed.claim_token is None:
        log.info("incident_capture_replayed", claim=claimed.result.value)
        return _IGNORED
    settled = False
    try:
        result = await work(found.data)
        if result.outcome in _COMPLETE:
            settled = await ports.claims.complete(key, {"outcome": result.outcome.value}, claimed.claim_token)
    finally:
        if not settled:
            await ports.claims.release(key, claimed.claim_token)
    log.info("incident_capture_completed", incident_id=found.data.id, outcome=result.outcome.value)
    return result


def _reported(result: OperationResult[None], link: str) -> CaptureResult:
    return CaptureResult(CaptureOutcome.DONE if result.is_success else _failure(result), link)


def _failure[T](result: OperationResult[T]) -> CaptureOutcome:
    logger.warning("incident_capture_step_failed", operation_status=result.status.value, error_code=result.error_code)
    return CaptureOutcome.UNCONFIRMED if result.error_code == ErrorCode.TIMEOUT else CaptureOutcome.FAILED
