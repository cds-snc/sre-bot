"""Status change: the record first, then the report status line, the list projection and the channel.

``change_status`` is the one status engine of the response subdomain: the slash
``status update`` command the archive (service/archive.py) and the update modal's
status field (entrypoints/slack_show.py) call it.

The record write is the commit point (decisions/incident-management.md): a
refused command check or a failed record write returns that failure and writes
nothing else. The followers (the report's status line, the list row's status
cell, the incident card, the notice in the record's conversation) run in that order after it; each
failure is logged and reported in its stage and never rolls the record back,
and the next followers still run. Repeating a status writes no record change and
reruns every follower, which is how a failed follower is repaired. The notice
goes to the record's conversation, only when it is writable, so an archived
channel never blocks the record. When the incident has a card, it is rebuilt from the
record first (``CardProjector.refresh``) and the notice replies in its thread; without
one, or when the card could not be refreshed or posted again, the notice is posted on
its own (decisions/incident-management.md, the incident card).
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import structlog

from contracts.languages import MultilingualText
from contracts.operations import OperationResult
from contracts.operations.status import OperationStatus
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentConversation,
    IncidentListProjection,
    IncidentReport,
    IncidentStore,
    MessageReference,
    conversation_is_writable,
    find_incident_for_conversation,
)
from features.incident.response.service.card import CardProjector

logger = structlog.get_logger()


class StageOutcome(StrEnum):
    """What happened to one follower write."""

    DONE = "done"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass(frozen=True)
class StageResult:
    """One follower write's outcome; a failure carries its classified status and code, a skip its reason."""

    outcome: StageOutcome
    status: OperationStatus | None = None
    error_code: str | None = None
    reason: str | None = None


_DONE = StageResult(StageOutcome.DONE)
NO_CARD = StageResult(StageOutcome.SKIPPED, reason="no_card")
"""The card stage of a change whose incident has no card to refresh."""


@dataclass(frozen=True)
class StatusChange:
    """A committed status change: the incident as written, its previous status and each follower's outcome.

    ``card_message`` is the incident card the notice replied under; ``None`` when it was posted on its own.
    """

    incident: Incident
    previous: IncidentStatus
    report: StageResult
    projection: StageResult
    channel: StageResult
    card: StageResult = NO_CARD
    card_message: MessageReference | None = None


async def change_status(
    incidents: IncidentStore,
    reports: IncidentReport,
    projection: IncidentListProjection,
    conversations: IncidentConversation,
    conversation: ConversationReference,
    status: IncidentStatus,
    *,
    at: datetime,
    notice: str | MultilingualText,
    cards: CardProjector | None = None,
) -> OperationResult[StatusChange]:
    """Set the status of the conversation's incident, then fan it out to the report, the list and the channel.

    Args:
        incidents: The incident store; its write is the commit point.
        reports: Writes the report's status line.
        projection: Writes the list row's status cell.
        conversations: Checks and posts to the record's conversation.
        conversation: The conversation the command came from.
        status: The new status.
        at: When the change is made; the opened time when it reopens the incident.
        notice: The text posted to the record's conversation, rendered by the caller.
        cards: Refreshes the incident's cards; ``None`` posts the notice on its own.

    Returns:
        The committed change with each follower's outcome; the command check's
        refusal or the record write's failure, with nothing else written.

    Raises:
        ValueError: ``at`` is naive (``IncidentStore.set_status``).
    """
    found = await find_incident_for_conversation(incidents, conversation)
    if not found.is_success or found.data is None:
        return OperationResult.error(
            status=found.status, message=found.message or "", error_code=found.error_code, retry_after=found.retry_after
        )
    previous = found.data.status
    log = logger.bind(incident_id=found.data.id, status=status.value, previous=previous.value)

    written = await incidents.set_status(found.data.id, status, at=at)
    if not written.is_success or written.data is None:
        log.warning("incident_status_record_write_failed", operation_status=written.status.value, error_code=written.error_code)
        return OperationResult.error(
            status=written.status, message=written.message or "", error_code=written.error_code, retry_after=written.retry_after
        )
    incident = written.data

    report = await _report_stage(reports, incident, status)
    listed = stage_result(await projection.update_status(incident, status))
    card, card_message = await card_stage(cards, incident)
    change = StatusChange(
        incident=incident,
        previous=previous,
        report=report,
        projection=listed,
        channel=await channel_stage(conversations, incident, notice, thread=card_message),
        card=card,
        card_message=card_message,
    )
    stages = (("report", change.report), ("projection", change.projection), ("card", change.card), ("channel", change.channel))
    for name, stage in stages:
        if stage.outcome is StageOutcome.FAILED:
            log.warning(
                "incident_status_stage_failed",
                stage=name,
                operation_status=stage.status.value if stage.status else None,
                error_code=stage.error_code,
            )
    log.info(
        "incident_status_changed",
        report=change.report.outcome.value,
        projection=change.projection.outcome.value,
        card=change.card.outcome.value,
        channel=change.channel.outcome.value,
    )
    return OperationResult.success(change)


async def _report_stage(reports: IncidentReport, incident: Incident, status: IncidentStatus) -> StageResult:
    if incident.report is None:
        return StageResult(StageOutcome.SKIPPED, reason="no_report")
    return stage_result(await reports.set_status_text(incident.report, status))


async def card_stage(cards: CardProjector | None, incident: Incident) -> tuple[StageResult, MessageReference | None]:
    """Rebuild the incident's cards from ``incident``; return the outcome and the card a notice replies under.

    A refresh that could not confirm every card shows the record (an edit refused, the
    re-read failed, out of attempts) is a failed stage, and the notice still replies
    under the card it has; the committed change stands either way.
    """
    if cards is None:
        return NO_CARD, None
    refreshed = await cards.refresh(incident)
    if not refreshed.is_success or refreshed.data is None:
        return stage_result(refreshed), None
    outcome = refreshed.data
    if outcome.card is None and outcome.settled:
        return NO_CARD, None
    if not outcome.settled:
        return StageResult(StageOutcome.FAILED, error_code=outcome.error_code), outcome.card
    return _DONE, outcome.card


async def channel_stage(
    conversations: IncidentConversation,
    incident: Incident,
    notice: str | MultilingualText,
    *,
    thread: MessageReference | None = None,
) -> StageResult:
    """Post ``notice`` to the record's conversation when it is writable; skipped otherwise, never blocking the record.

    ``thread`` is the incident card the notice replies under; a card in another conversation is not replied to.
    """
    writable = await conversation_is_writable(conversations, incident.conversation)
    if not writable.is_success:
        return stage_result(writable)
    if not writable.data or incident.conversation is None:
        return StageResult(StageOutcome.SKIPPED, reason="not_writable")
    return stage_result(await post_notice(conversations, incident.conversation, notice, thread=thread))


async def post_notice(
    conversations: IncidentConversation,
    conversation: ConversationReference,
    notice: str | MultilingualText,
    *,
    thread: MessageReference | None,
) -> OperationResult[MessageReference]:
    """Post ``notice`` in ``conversation``, as a reply under ``thread`` when that card is in the same conversation."""
    card = thread_in(conversation, thread)
    if card is None:
        return await conversations.post(conversation, notice)
    return await conversations.post(conversation, notice, thread=card)


def thread_in(conversation: ConversationReference, card: MessageReference | None) -> MessageReference | None:
    """``card`` when it is a message in ``conversation``, else ``None``: a reply stays in the conversation posted to."""
    if card is None:
        return None
    same = (card.system, card.tenant, card.conversation_id) == (conversation.system, conversation.tenant, conversation.vendor_id)
    return card if same else None


def stage_result[T](result: OperationResult[T]) -> StageResult:
    """Map one write's result to its stage outcome: done, or failed with its status and code."""
    if result.is_success:
        return _DONE
    return StageResult(StageOutcome.FAILED, status=result.status, error_code=result.error_code)
