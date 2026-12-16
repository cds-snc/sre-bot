"""Field update: the record first, then the list row on a time change, then the notice in the record's conversation.

``update_fields`` writes the severity, the three times and the security flag the
update modal changes (entrypoints/slack_show.py); the status field goes through
``change_status`` instead, which also moves the report and the list.

The record write is the commit point (decisions/incident-management.md): a
refused command check or a failed record write returns that failure and writes
and posts nothing. Turning the security flag off lets more people see the
incident, so it needs one of the configured incident roles; turning it on is
open to everyone (decisions/incident-coordination.md). Each change of the flag
is logged with who made it. The list sheet projects the three times (F to J), so
a change naming one of them writes the time cells of the incident's list row (its
full row when it has none keyed), never its status; any other change skips it. A
lost guard is already re-read and recomputed once inside the store, so nothing
here retries (decisions/outbound-clients.md). Turning the flag on never
converts the conversation, which only a person can do: the caller's reminder is
posted while it is public. The notice goes to the record's
conversation only when it is writable; a failed list write or a failed or skipped
notice is reported and never rolls the record back. Repeating a value writes no
change and posts the notice again. When the incident has a card, it is rebuilt from the
record before the notice, which replies in its thread; the reminder asks people in the
conversation to act, so it is always posted on its own (decisions/incident-coordination.md).
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

import structlog

from contracts.languages import MultilingualText
from contracts.operations import OperationResult
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentChanges,
    IncidentConversation,
    IncidentListProjection,
    IncidentStore,
    check_incident_role,
    find_incident_for_conversation,
)
from features.incident.response.service.card import CardProjector
from features.incident.response.service.status import (
    NO_CARD,
    StageOutcome,
    StageResult,
    card_stage,
    channel_stage,
    stage_result,
)

logger = structlog.get_logger()

# The record fields the list sheet shows among those the update modal changes.
_LISTED_FIELDS = frozenset({"impact_started_at", "detected_at", "impact_ended_at"})


@dataclass(frozen=True)
class FieldsChange:
    """A committed field update: the incident as written, as it was before, and the list's and notice's outcomes."""

    incident: Incident
    previous: Incident
    projection: StageResult
    channel: StageResult
    card: StageResult = NO_CARD


async def update_fields(
    incidents: IncidentStore,
    projection: IncidentListProjection,
    conversations: IncidentConversation,
    conversation: ConversationReference,
    changes: IncidentChanges,
    *,
    by: str,
    at: datetime,
    notice: str | MultilingualText,
    security_flag_change_roles: Collection[IncidentRole],
    public_reminder: str | MultilingualText | None = None,
    cards: CardProjector | None = None,
) -> OperationResult[FieldsChange]:
    """Write ``changes`` to the conversation's incident, then its list row on a time change, then post ``notice``.

    Args:
        incidents: The incident store; its write is the commit point.
        projection: Writes the incident's list row times when ``changes`` names a time.
        conversations: Checks and posts to the record's conversation.
        conversation: The conversation the modal was opened from.
        changes: The fields to write.
        by: Platform user id of who made the change; the severity entry's author.
        at: When the change is made.
        notice: The text posted to the record's conversation, rendered by the caller.
        security_flag_change_roles: The incident roles that may turn the security flag off; at least one.
        public_reminder: The text posted when the change turns the security flag on while the conversation is
            public; ``None`` posts none.
        cards: Refreshes the incident's cards; ``None`` posts the notice on its own.

    Returns:
        The committed change with the list's and the notice's outcomes; the
        command check's refusal, ``INCIDENT_ROLE_REQUIRED`` when ``by`` may not
        turn the security flag off, or the record write's failure, with nothing
        written or posted.

    Raises:
        ValueError: ``by`` is blank or ``at`` is naive (``IncidentStore.update_fields``).
    """
    found = await find_incident_for_conversation(incidents, conversation)
    if not found.is_success or found.data is None:
        return OperationResult.error(
            status=found.status, message=found.message or "", error_code=found.error_code, retry_after=found.retry_after
        )
    log = logger.bind(incident_id=found.data.id, fields=sorted(changes.named()))

    flag = changes.named().get("security_incident", found.data.security_incident)
    flag_changes = flag is not found.data.security_incident
    role: IncidentRole | None = None
    if flag_changes and flag is False:
        allowed = check_incident_role(found.data, by, security_flag_change_roles)
        if not allowed.is_success:
            return OperationResult.error(status=allowed.status, message=allowed.message or "", error_code=allowed.error_code)
        role = allowed.data

    # What the role check read has to hold at the write too: a role moved, or the flag turned on, in between is a conflict.
    checked = {"security_incident", *security_flag_change_roles} if changes.named().get("security_incident") is False else set()
    written = await incidents.update_fields(
        found.data.id, changes, by=by, at=at, expected={field: getattr(found.data, field) for field in sorted(checked)}
    )
    if not written.is_success or written.data is None:
        log.warning("incident_fields_record_write_failed", operation_status=written.status.value, error_code=written.error_code)
        return OperationResult.error(
            status=written.status, message=written.message or "", error_code=written.error_code, retry_after=written.retry_after
        )

    if flag_changes:
        log.info("incident_security_flag_changed", user_id=by, security_incident=flag, role=role.value if role else None)

    listed = (
        stage_result(await projection.update_times(written.data))
        if _LISTED_FIELDS & changes.named().keys()
        else StageResult(StageOutcome.SKIPPED, reason="not_listed")
    )
    card, card_message = await card_stage(cards, written.data)
    change = FieldsChange(
        incident=written.data,
        previous=found.data,
        projection=listed,
        channel=await channel_stage(conversations, written.data, notice, thread=card_message),
        card=card,
    )
    reminded = (
        await _remind(conversations, written.data, public_reminder)
        if flag_changes and flag is True and public_reminder is not None
        else StageResult(StageOutcome.SKIPPED, reason="not_needed")
    )
    stages = (
        ("projection", change.projection),
        ("card", change.card),
        ("channel", change.channel),
        ("public_reminder", reminded),
    )
    for name, stage in stages:
        if stage.outcome is StageOutcome.FAILED:
            log.warning(
                "incident_fields_stage_failed",
                stage=name,
                operation_status=stage.status.value if stage.status else None,
                error_code=stage.error_code,
            )
    log.info(
        "incident_fields_updated",
        projection=change.projection.outcome.value,
        card=change.card.outcome.value,
        channel=change.channel.outcome.value,
    )
    return OperationResult.success(change)


async def _remind(conversations: IncidentConversation, incident: Incident, reminder: str | MultilingualText) -> StageResult:
    """Post ``reminder`` to the incident's conversation while it is public; a failed check posts nothing."""
    if incident.conversation is None:
        return StageResult(StageOutcome.SKIPPED, reason="no_conversation")
    private = await conversations.is_private(incident.conversation)
    if not private.is_success:
        return stage_result(private)
    if private.data:
        return StageResult(StageOutcome.SKIPPED, reason="private")
    return await channel_stage(conversations, incident, reminder)
