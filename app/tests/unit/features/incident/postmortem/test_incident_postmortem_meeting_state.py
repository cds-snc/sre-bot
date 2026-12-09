"""The postmortem meeting's state, derived from the calendar and never stored.

The meeting scheduler is the in-memory fake, seeded with the meeting the incident's
reference names. ``now`` is fixed, and the meeting's end is placed around it so
that each state is reached at its boundary. A ``get`` failure seeded on the fake
shows that an incident without a reference is answered without a calendar call, and
that any other failed read comes back classified, never as a state.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.in_memory import InMemoryMeetingScheduler
from features.incident.core.api import Incident, MeetingStatus, PostmortemMeetingReference, ScheduledMeeting
from features.incident.postmortem.service.meeting import MeetingState, meeting_state
from tests.factories.incident import GOOGLE_TENANT, incident_on

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
MEETING_ID = "meeting1"


def _scheduler(start: datetime, *, minutes: int = 30) -> InMemoryMeetingScheduler:
    scheduler = InMemoryMeetingScheduler()
    scheduler.meetings[MEETING_ID] = ScheduledMeeting(
        id=MEETING_ID,
        title="Retro",
        start=start,
        end=start + timedelta(minutes=minutes),
        status=MeetingStatus.CONFIRMED,
        url="https://calendar.example/meeting1",
        video_url=None,
        attendees=("ic@example.org",),
    )
    return scheduler


def _incident(*, with_reference: bool = True) -> Incident:
    incident = incident_on("C0INC", "INC1")
    if not with_reference:
        return incident
    reference = PostmortemMeetingReference(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id=MEETING_ID)
    return replace(incident, postmortem_meeting=reference)


async def test_no_reference_is_none_without_reading_the_calendar() -> None:
    scheduler = InMemoryMeetingScheduler(fail_with=OperationResult.transient_error("calendar down", "CALENDAR_DOWN"))

    result = await meeting_state(scheduler, _incident(with_reference=False), now=NOW)

    assert result.is_success
    assert result.data is not None
    assert result.data.state is MeetingState.NONE
    assert result.data.meeting is None


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (NOW + timedelta(days=1), MeetingState.UPCOMING),
        (NOW - timedelta(minutes=10), MeetingState.UPCOMING),
        (NOW - timedelta(minutes=30), MeetingState.ENDED),
        (NOW - timedelta(days=1), MeetingState.ENDED),
    ],
    ids=["later", "in-progress", "ends-now", "yesterday"],
)
async def test_the_state_follows_the_meetings_end_on_the_calendar(start: datetime, expected: MeetingState) -> None:
    result = await meeting_state(_scheduler(start), _incident(), now=NOW)

    assert result.data is not None
    assert result.data.state is expected
    assert result.data.meeting is not None
    assert result.data.meeting.id == MEETING_ID


async def test_a_meeting_gone_from_the_calendar_is_missing() -> None:
    scheduler = _scheduler(NOW + timedelta(days=1))
    await scheduler.delete(MEETING_ID)

    result = await meeting_state(scheduler, _incident(), now=NOW)

    assert result.data is not None
    assert result.data.state is MeetingState.MISSING
    assert result.data.meeting is None


async def test_a_failed_read_is_returned_classified() -> None:
    scheduler = _scheduler(NOW + timedelta(days=1))
    scheduler.fail_on["get"] = OperationResult.transient_error("calendar down", "CALENDAR_DOWN")

    result = await meeting_state(scheduler, _incident(), now=NOW)

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert result.error_code == "CALENDAR_DOWN"
