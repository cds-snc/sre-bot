"""The schedule's write of the meeting reference: a compare-and-set on the meeting id it read.

Every port is its in-memory fake and the wording is a stub. A rival booking is staged
by a store that writes another meeting's reference just before the schedule's own
write, as a second schedule with another key would between the read and the write.
Assertions read what the store was asked to expect, what the calendar still holds,
what the person is shown, and what was posted, sent and logged: a booking that lost
to another meeting is deleted (its invitees get the cancellation) unless it was a
replay, and the person sees the meeting that won.
"""

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from contracts.languages import MultilingualText
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.adapters.google_calendar import meeting_event_id
from features.incident.core.adapters.in_memory import (
    InMemoryCalendarAvailability,
    InMemoryIncidentConversation,
    InMemoryIncidentStore,
    InMemoryMeetingScheduler,
)
from features.incident.core.api import (
    Incident,
    MeetingRequest,
    PostmortemMeetingReference,
    ReferenceKind,
    ScheduledMeeting,
)
from features.incident.core.domain import ResourceReference
from features.incident.postmortem.adapters.in_memory import (
    InMemoryAttendeeDirectory,
    InMemoryHolidayCalendar,
    InMemoryPostmortemEventSink,
)
from features.incident.postmortem.domain import HolidayLookupFailure, SlotPolicy
from features.incident.postmortem.service.schedule import SchedulePorts, ScheduleRequest, ScheduleState, schedule
from tests.factories.incident import GOOGLE_TENANT, incident_on, slack_conversation

pytestmark = pytest.mark.unit

CHANNEL = "C0INC"
CONVERSATION = slack_conversation(CHANNEL)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
POLICY = SlotPolicy(
    time_zone="America/Toronto",
    window_start=time(13, 0),
    window_end=time(15, 0),
    weekdays=frozenset({1, 2, 3, 4, 5}),
    duration=timedelta(minutes=30),
    step=timedelta(minutes=30),
    search_days=10,
    optional_quorum_percent=50,
)
# The id of the meeting the schedule books under the incident's first key.
LOST_ID = meeting_event_id("INC1:postmortem:first")


class StubTexts:
    """Tags each text; the guard's assertions never read wording."""

    def meeting_label(self) -> MultilingualText:
        return MultilingualText((("en-US", "Retro"),))

    def meeting_description(self, incident: Incident) -> MultilingualText:
        return MultilingualText((("en-US", incident.id),))

    def report_title(self) -> str:
        return "report"

    def scheduled_notice(self, meeting: ScheduledMeeting, *, recreated: bool, holidays_unavailable: bool) -> MultilingualText:
        return MultilingualText((("en-US", f"notice {meeting.id}"),))


class RecordingStore(InMemoryIncidentStore):
    """Records each reference write's expected meeting id; ``rival`` is written first, once, as a racing booking would."""

    def __init__(self) -> None:
        super().__init__()
        self.expected: list[str | None] = []
        self.rival: PostmortemMeetingReference | None = None
        self.fail_once: OperationResult[Incident] | None = None

    async def replace_reference(
        self, incident_id: str, kind: ReferenceKind, reference: ResourceReference | None, *, expected_vendor_id: str | None
    ) -> OperationResult[Incident]:
        self.expected.append(expected_vendor_id)
        if self.fail_once is not None:
            failed, self.fail_once = self.fail_once, None
            return failed
        if self.rival is not None:
            rival, self.rival = self.rival, None
            await self.set_reference(incident_id, kind, rival)
        return await super().replace_reference(incident_id, kind, reference, expected_vendor_id=expected_vendor_id)


def _ports(store: RecordingStore, incident: Incident) -> SchedulePorts:
    store.seed(incident)
    return SchedulePorts(
        incidents=store,
        conversations=InMemoryIncidentConversation(tenant=CONVERSATION.tenant, open_ids=(CHANNEL,)),
        scheduler=InMemoryMeetingScheduler(),
        availability=InMemoryCalendarAvailability(),
        holidays=InMemoryHolidayCalendar(),
        attendees=InMemoryAttendeeDirectory({"U0IC": "ic@example.org"}),
        events=InMemoryPostmortemEventSink(),
    )


def _incident() -> Incident:
    return replace(incident_on(CHANNEL, "INC1"), incident_commander="U0IC")


async def _schedule(ports: SchedulePorts) -> Any:
    request = ScheduleRequest(user_id="U0ASKER", required=("U0IC",), optional=(), start_after_days=1, now=NOW)
    return await schedule(
        ports,
        CONVERSATION,
        request,
        policy=POLICY,
        holiday_failure=HolidayLookupFailure.PROCEED,
        texts=StubTexts(),
        meeting_tenant=GOOGLE_TENANT,
        roles=(IncidentRole.INCIDENT_COMMANDER,),
        max_meetings=10,
    )


async def _book_rival(scheduler: InMemoryMeetingScheduler) -> PostmortemMeetingReference:
    """A meeting another schedule booked under another key, and its reference."""
    start = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
    booked = await scheduler.create(
        MeetingRequest(
            title="Rival",
            label=MultilingualText((("en-US", "Retro"),)),
            description=MultilingualText((("en-US", "rival"),)),
            start=start,
            end=start + timedelta(minutes=30),
            time_zone=POLICY.time_zone,
            attendees=("ops@example.org",),
            idempotency_key="INC1:postmortem:rival",
        )
    )
    assert booked.data is not None
    meeting = booked.data.meeting
    return PostmortemMeetingReference(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id=meeting.id, url=meeting.url)


def _scheduler(ports: SchedulePorts) -> InMemoryMeetingScheduler:
    assert isinstance(ports.scheduler, InMemoryMeetingScheduler)
    return ports.scheduler


def _sent(ports: SchedulePorts) -> list[Any]:
    assert isinstance(ports.events, InMemoryPostmortemEventSink)
    return ports.events.sent


def _posts(ports: SchedulePorts) -> list[Any]:
    assert isinstance(ports.conversations, InMemoryIncidentConversation)
    return list(ports.conversations.posts_in(CONVERSATION))


async def test_a_first_booking_expects_no_meeting_on_the_record() -> None:
    store = RecordingStore()
    ports = _ports(store, _incident())

    result = await _schedule(ports)

    assert result.data.state is ScheduleState.BOOKED
    assert store.expected == [None]
    stored = (await store.get("INC1")).data
    assert stored is not None and stored.postmortem_meeting is not None
    assert stored.postmortem_meeting.vendor_id == result.data.meeting.id


async def test_a_recreated_booking_expects_the_deleted_meeting_it_read() -> None:
    store = RecordingStore()
    ports = _ports(store, _incident())
    first = await _schedule(ports)
    await _scheduler(ports).delete(first.data.meeting.id)

    result = await _schedule(ports)

    assert result.data.state is ScheduleState.RECREATED
    assert store.expected == [None, first.data.meeting.id]


async def test_a_new_booking_that_loses_to_another_meeting_is_deleted_and_the_winner_shown() -> None:
    store = RecordingStore()
    ports = _ports(store, _incident())
    store.rival = await _book_rival(_scheduler(ports))

    with capture_logs() as logs:
        result = await _schedule(ports)

    assert result.is_success
    assert result.data.state is ScheduleState.ALREADY_SCHEDULED
    assert result.data.meeting.id == await _stored_meeting_id(store)
    assert _scheduler(ports).deletions == [LOST_ID]
    assert _posts(ports) == []
    assert _sent(ports) == []
    [superseded] = [log for log in logs if log["event"] == "postmortem_meeting_superseded"]
    assert superseded["meeting_id"] == LOST_ID
    assert superseded["current_meeting_id"] == result.data.meeting.id


async def test_a_replayed_booking_that_loses_is_not_deleted_and_the_winner_shown() -> None:
    store = RecordingStore()
    ports = _ports(store, _incident())
    store.fail_once = OperationResult.transient_error("throttled", "DYNAMODB_THROTTLED")
    first = await _schedule(ports)
    store.rival = await _book_rival(_scheduler(ports))

    result = await _schedule(ports)

    assert result.data.state is ScheduleState.ALREADY_SCHEDULED
    assert result.data.meeting.id != first.data.meeting.id
    assert _scheduler(ports).deletions == []
    assert len(_sent(ports)) == 1


async def test_a_failed_delete_of_the_lost_booking_is_logged_at_error_with_its_id() -> None:
    store = RecordingStore()
    ports = _ports(store, _incident())
    store.rival = await _book_rival(_scheduler(ports))
    scheduler = _scheduler(ports)
    original_delete = scheduler.delete

    async def failing_delete(meeting_id: str) -> OperationResult[None]:
        return OperationResult.transient_error("calendar down", "GOOGLE_UNAVAILABLE")

    scheduler.delete = failing_delete  # type: ignore[method-assign]
    with capture_logs() as logs:
        result = await _schedule(ports)
    scheduler.delete = original_delete  # type: ignore[method-assign]

    assert result.data.state is ScheduleState.ALREADY_SCHEDULED
    [failed] = [log for log in logs if log["event"] == "postmortem_meeting_superseded_delete_failed"]
    assert failed["log_level"] == "error"
    assert failed["meeting_id"] == LOST_ID
    assert failed["error_code"] == "GOOGLE_UNAVAILABLE"
    assert _sent(ports) == []


async def test_a_conflict_with_the_reference_unchanged_keeps_the_booking_and_warns() -> None:
    """A record that refuses the write without another meeting on it (a legacy record) is not a lost race."""
    store = RecordingStore()
    ports = _ports(store, _incident())
    store.fail_once = OperationResult.permanent_error("record not at end state", ErrorCode.INCIDENT_RECORD_CONFLICT)

    with capture_logs() as logs:
        result = await _schedule(ports)

    assert result.data.state is ScheduleState.BOOKED
    assert _scheduler(ports).deletions == []
    assert len(_sent(ports)) == 1
    assert any(log["event"] == "postmortem_meeting_reference_failed" and log["log_level"] == "warning" for log in logs)


async def _stored_meeting_id(store: RecordingStore) -> str:
    """The meeting id the record holds after the run."""
    stored = (await store.get("INC1")).data
    assert stored is not None and stored.postmortem_meeting is not None
    return stored.postmortem_meeting.vendor_id
