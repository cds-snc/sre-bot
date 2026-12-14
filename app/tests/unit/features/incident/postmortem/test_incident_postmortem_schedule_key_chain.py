"""The booking keys a schedule tries: past deleted and ended meetings, up to the configured bound.

Every port is its in-memory fake and the wording is a stub. An incident's first meeting
is booked under its first key and each later one under a key naming the meeting before
it, so assertions read the keys booked, what the record names and what the person is
shown. A cancelled meeting is staged as the cancel leaves it: deleted from the calendar
with no reference on the record. ``now`` is Tuesday 1 December 2026 at 12:00Z; an ended
meeting is a booked one moved by hand to the day before. Booking when the record names no
meeting, or one deleted outside the bot, is open to anyone; a follow-up to an ended
meeting needs one of the change roles (here the commander, U0IC), checked before any
calendar is searched.
"""

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from contracts.languages import MultilingualText
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.adapters.google_calendar import meeting_event_id
from features.incident.core.adapters.in_memory import (
    InMemoryCalendarAvailability,
    InMemoryIncidentConversation,
    InMemoryIncidentStore,
    InMemoryMeetingScheduler,
)
from features.incident.core.api import Incident, ReferenceKind, ScheduledMeeting
from features.incident.postmortem.adapters.in_memory import (
    InMemoryAttendeeDirectory,
    InMemoryHolidayCalendar,
    InMemoryPostmortemEventSink,
)
from features.incident.postmortem.domain import HolidayLookupFailure, SlotPolicy
from features.incident.postmortem.service.schedule import (
    SchedulePorts,
    ScheduleRequest,
    ScheduleState,
    booking_key,
    schedule,
)
from tests.factories.incident import GOOGLE_TENANT, incident_on, slack_conversation

pytestmark = pytest.mark.unit

CHANNEL = "C0INC"
CONVERSATION = slack_conversation(CHANNEL)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
YESTERDAY = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)
COMMANDER = "U0IC"
MEMBER = "U0BO"
ROLES = (IncidentRole.INCIDENT_COMMANDER,)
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


class StubTexts:
    """Tags each notice with whether it replaces a deleted meeting."""

    def meeting_label(self) -> MultilingualText:
        return MultilingualText((("en-US", "Retro"),))

    def meeting_description(self, incident: Incident) -> MultilingualText:
        return MultilingualText((("en-US", incident.id),))

    def report_title(self) -> str:
        return "report"

    def scheduled_notice(self, meeting: ScheduledMeeting, *, recreated: bool, holidays_unavailable: bool) -> MultilingualText:
        return MultilingualText((("en-US", f"recreated={recreated}"),))


class _World:
    """The incident's fakes, the schedule under test and the ways a meeting leaves the calendar or ends."""

    def __init__(self) -> None:
        self.store = InMemoryIncidentStore()
        self.store.seed(replace(incident_on(CHANNEL, "INC1"), incident_commander=COMMANDER))
        self.scheduler = InMemoryMeetingScheduler()
        self.availability = InMemoryCalendarAvailability()
        self.conversations = InMemoryIncidentConversation(tenant=CONVERSATION.tenant, open_ids=(CHANNEL,))
        self.events = InMemoryPostmortemEventSink()
        self.ports = SchedulePorts(
            incidents=self.store,
            conversations=self.conversations,
            scheduler=self.scheduler,
            availability=self.availability,
            holidays=InMemoryHolidayCalendar(),
            attendees=InMemoryAttendeeDirectory({COMMANDER: "ic@example.org"}),
            events=self.events,
        )

    async def schedule(self, user_id: str = MEMBER, *, max_meetings: int = 10) -> OperationResult[Any]:
        return await schedule(
            self.ports,
            CONVERSATION,
            ScheduleRequest(user_id=user_id, required=(COMMANDER,), optional=(), start_after_days=1, now=NOW),
            policy=POLICY,
            holiday_failure=HolidayLookupFailure.PROCEED,
            texts=StubTexts(),
            meeting_tenant=GOOGLE_TENANT,
            roles=ROLES,
            max_meetings=max_meetings,
        )

    async def book(self, user_id: str = MEMBER) -> str:
        """Book a meeting; return its id."""
        result = await self.schedule(user_id)
        assert result.data is not None and result.data.state is ScheduleState.BOOKED
        return str(result.data.meeting.id)

    async def cancelled(self, meeting_id: str) -> None:
        await self.scheduler.delete(meeting_id)
        await self.forget(meeting_id)

    async def forget(self, meeting_id: str) -> None:
        """Leave the record without the meeting's reference."""
        removed = await self.store.replace_reference(
            "INC1", ReferenceKind.POSTMORTEM_MEETING, None, expected_vendor_id=meeting_id
        )
        assert removed.is_success

    def ended(self, meeting_id: str) -> None:
        self.scheduler.edit_by_hand(meeting_id, start=YESTERDAY, end=YESTERDAY + timedelta(minutes=30))

    async def stored_id(self) -> str | None:
        incident = (await self.store.get("INC1")).data
        assert incident is not None
        return incident.postmortem_meeting.vendor_id if incident.postmortem_meeting is not None else None

    def keys(self) -> list[str]:
        return [request.idempotency_key for request in self.scheduler.requests]


def test_the_first_key_names_the_incident_and_a_later_one_the_meeting_before_it() -> None:
    assert booking_key("INC1", None) == "INC1:postmortem:first"
    assert booking_key("INC1", "abc") == "INC1:postmortem:after:abc"


async def test_after_a_cancel_anyone_books_under_the_key_naming_the_cancelled_meeting() -> None:
    world = _World()
    first = await world.book()
    await world.cancelled(first)

    result = await world.schedule(MEMBER)

    assert result.data.state is ScheduleState.BOOKED
    assert world.keys() == ["INC1:postmortem:first", f"INC1:postmortem:after:{first}"]
    assert await world.stored_id() == result.data.meeting.id == meeting_event_id(f"INC1:postmortem:after:{first}")
    assert world.conversations.posts_in(CONVERSATION)[-1] == "recreated=False"


async def test_each_cancelled_meeting_adds_one_key_to_the_chain() -> None:
    world = _World()
    first = await world.book()
    await world.cancelled(first)
    second = await world.book()
    await world.cancelled(second)

    third = await world.book()

    assert world.keys()[-1] == f"INC1:postmortem:after:{second}"
    assert await world.stored_id() == third


async def test_a_replayed_meeting_that_ended_is_passed() -> None:
    """The record lost its reference to a held meeting: its key answers that meeting, which is no booking."""
    world = _World()
    first = await world.book()
    world.ended(first)
    await world.forget(first)

    result = await world.schedule()

    assert result.data.state is ScheduleState.BOOKED
    assert world.keys()[-1] == f"INC1:postmortem:after:{first}"
    assert len(world.events.sent) == 2


async def test_a_replayed_upcoming_meeting_is_shown_and_its_reference_written_again() -> None:
    world = _World()
    first = await world.book()
    await world.forget(first)

    result = await world.schedule()

    assert result.data.state is ScheduleState.ALREADY_SCHEDULED
    assert await world.stored_id() == first
    assert len(world.keys()) == 1


async def test_a_role_holders_follow_up_replaces_the_ended_meeting_and_leaves_it_on_the_calendar() -> None:
    world = _World()
    first = await world.book()
    world.ended(first)

    result = await world.schedule(COMMANDER)

    assert result.data.state is ScheduleState.BOOKED
    assert world.keys()[-1] == f"INC1:postmortem:after:{first}"
    assert await world.stored_id() == result.data.meeting.id != first
    assert first in world.scheduler.meetings
    assert world.scheduler.deletions == []
    assert [event.meeting_id for event in world.events.sent] == [first, result.data.meeting.id]


async def test_a_repeated_follow_up_shows_the_one_booked() -> None:
    world = _World()
    first = await world.book()
    world.ended(first)
    followed = await world.schedule(COMMANDER)

    again = await world.schedule(MEMBER)

    assert again.data.state is ScheduleState.ALREADY_SCHEDULED
    assert again.data.meeting == followed.data.meeting
    assert len(world.keys()) == 2


async def test_a_follow_up_without_a_role_is_refused_before_any_calendar_is_searched() -> None:
    world = _World()
    first = await world.book()
    world.ended(first)
    searches = len(world.availability.queries)

    result = await world.schedule(MEMBER)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED
    assert len(world.availability.queries) == searches
    assert len(world.keys()) == 1
    assert await world.stored_id() == first


async def test_a_meeting_is_ended_from_its_end_time_on() -> None:
    world = _World()
    first = await world.book()
    world.scheduler.edit_by_hand(first, start=NOW - timedelta(minutes=30), end=NOW + timedelta(seconds=1))

    in_progress = await world.schedule(COMMANDER)
    world.scheduler.edit_by_hand(first, end=NOW)
    at_its_end = await world.schedule(COMMANDER)

    assert in_progress.data.state is ScheduleState.ALREADY_SCHEDULED
    assert at_its_end.data.state is ScheduleState.BOOKED


async def test_a_deleted_meeting_whose_replacement_was_deleted_too_is_walked_past() -> None:
    """The replacement's reference was never written, so the record still names the first deleted meeting."""
    world = _World()
    first = await world.book()
    before = (await world.store.get("INC1")).data
    assert before is not None
    await world.scheduler.delete(first)
    second = (await world.schedule()).data.meeting.id
    await world.scheduler.delete(second)
    world.store.seed(before)

    result = await world.schedule()

    assert result.data.state is ScheduleState.RECREATED
    assert result.data.previous_meeting_id == first
    assert world.keys()[-1] == f"INC1:postmortem:after:{second}"


async def test_the_bound_refuses_once_every_key_it_allows_is_passed() -> None:
    world = _World()
    for _ in range(2):
        await world.cancelled(await world.book())

    with capture_logs() as logs:
        refused = await world.schedule(max_meetings=2)
    allowed = await world.schedule(max_meetings=3)

    assert refused.is_success
    assert refused.data.state is ScheduleState.LIMIT_REACHED
    assert refused.data.meeting is None
    [limit] = [log for log in logs if log["event"] == "postmortem_meeting_limit_reached"]
    assert (limit["log_level"], limit["max_meetings"]) == ("warning", 2)
    assert allowed.data.state is ScheduleState.BOOKED


async def test_a_calendar_that_is_not_there_is_a_failure_not_a_passed_key() -> None:
    """A wrong calendar id answers NOT_FOUND as a status; only a deleted key is a permanent NOT_FOUND."""
    world = _World()
    world.scheduler.fail_on["create"] = OperationResult.error(
        OperationStatus.NOT_FOUND, "no such calendar", error_code=ErrorCode.NOT_FOUND
    )

    with capture_logs() as logs:
        result = await world.schedule()

    assert result.status is OperationStatus.NOT_FOUND
    assert "postmortem_booking_key_passed" not in [log["event"] for log in logs]
