"""Field update: the record first, then the list row on a time change, then the notice in the record's conversation.

``update_fields`` writes the severity, the three times and the security flag the
update modal changes (entrypoints/slack_show.py); the status field goes through
``change_status`` instead, which also moves the report and the list.

The record write is the commit point (decisions/incident-management.md): a
refused command check or a failed record write returns that failure and writes
and posts nothing. The list sheet projects the three times (F to J), so a change
naming one of them writes the time cells of the incident's list row (its full
row when it has none keyed), never its status; any other change skips it. A lost guard is already re-read and recomputed once inside the store,
so nothing here retries (decisions/outbound-clients.md). The notice goes to the
record's conversation only when it is writable; a failed list write or a failed
or skipped notice is reported and never rolls the record back. Repeating a value writes no change and
posts the notice again.
"""

from dataclasses import dataclass
from datetime import datetime

import structlog

from contracts.languages import MultilingualText
from contracts.operations import OperationResult
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentChanges,
    IncidentConversation,
    IncidentListProjection,
    IncidentStore,
    find_incident_for_conversation,
)
from features.incident.response.service.status import StageOutcome, StageResult, channel_stage, stage_result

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

    Returns:
        The committed change with the list's and the notice's outcomes; the
        command check's refusal or the record write's failure, with nothing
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

    written = await incidents.update_fields(found.data.id, changes, by=by, at=at)
    if not written.is_success or written.data is None:
        log.warning("incident_fields_record_write_failed", operation_status=written.status.value, error_code=written.error_code)
        return OperationResult.error(
            status=written.status, message=written.message or "", error_code=written.error_code, retry_after=written.retry_after
        )

    listed = (
        stage_result(await projection.update_times(written.data))
        if _LISTED_FIELDS & changes.named().keys()
        else StageResult(StageOutcome.SKIPPED, reason="not_listed")
    )
    change = FieldsChange(
        incident=written.data,
        previous=found.data,
        projection=listed,
        channel=await channel_stage(conversations, written.data, notice),
    )
    for name, stage in (("projection", change.projection), ("channel", change.channel)):
        if stage.outcome is StageOutcome.FAILED:
            log.warning(
                "incident_fields_stage_failed",
                stage=name,
                operation_status=stage.status.value if stage.status else None,
                error_code=stage.error_code,
            )
    log.info("incident_fields_updated", projection=change.projection.outcome.value, channel=change.channel.outcome.value)
    return OperationResult.success(change)
