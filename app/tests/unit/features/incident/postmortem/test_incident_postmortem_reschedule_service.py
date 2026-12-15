"""Rescheduling the postmortem meeting through the reschedule service, over the in-memory fakes.

Every port is its in-memory fake, and the wording is a stub that tags the notice,
so assertions read what was patched, posted and sent. ``now`` is Tuesday 1 December
2026 at 12:00Z, and the meeting is booked on the first candidate, 2 December at 13:00
EST (18:00Z). Its invitees are the commander and a guest added in the calendar, and
the incident's operations lead is not invited. The search starts the next day, so
the candidates that day are 18:00Z (the current time, never offered again), 18:30Z,
19:00Z and 19:30Z.

The assertions pin these rules:
- The role check runs before any calendar call; a failing calendar shows it.
- An ended or missing meeting and a past picked time are outcomes, never patched.
- Every current role holder must attend, and the event's other invitees are invited.
- A time-only patch leaves the invitees out of the change.
- A replaced list is sent whole.
- The notice and the rescheduled event follow a patch, and only a patch.
- The patch applies only to the meeting as it was read: a meeting changed meanwhile
  (another reschedule, a hand edit) is an outcome with nothing posted or sent.
- A request carrying the version the person was shown acts on that version: a meeting
  at another version is an outcome with nothing patched, posted or sent, and a request
  without one acts on the version read at submission.
- The reschedule view's prefill is role-checked first, defaults the pickers as the
  schedule view does, and names the event's invitees no picked person accounts for.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest

from contracts.languages import MultilingualText
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.adapters.in_memory import (
    InMemoryCalendarAvailability,
    InMemoryIncidentConversation,
    InMemoryIncidentStore,
    InMemoryMeetingScheduler,
    SeededAccount,
)
from features.incident.core.api import (
    BusyInterval,
    Incident,
    MeetingStatus,
    PostmortemMeetingReference,
    ScheduledMeeting,
)
from features.incident.postmortem.adapters.in_memory import (
    InMemoryAttendeeDirectory,
    InMemoryHolidayCalendar,
    InMemoryPostmortemEventSink,
)
from features.incident.postmortem.domain import Attendee, HolidayLookupFailure, NoSlotReason, SlotPolicy
from features.incident.postmortem.interfaces import MeetingRescheduledEvent
from features.incident.postmortem.service.meeting import (
    Invitees,
    MeetingState,
    RescheduleRequest,
    RescheduleState,
    current_meeting,
    prepare_reschedule,
    reschedule,
)
from features.incident.postmortem.service.schedule import SchedulePorts
from tests.factories.incident import GOOGLE_TENANT, incident_on, slack_conversation

pytestmark = pytest.mark.unit

CHANNEL = "C0INC"
CONVERSATION = slack_conversation(CHANNEL)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
BOOKED = datetime(2026, 12, 2, 18, 0, tzinfo=UTC)
MEETING_ID = "meeting1"
EMAILS: dict[str, str | None] = {"U0IC": "ic@example.org", "U0OPS": "ops@example.org", "U0BO": "bo@example.org"}
ROLES = frozenset({IncidentRole.INCIDENT_COMMANDER, IncidentRole.OPERATIONS_LEAD, IncidentRole.POSTMORTEM_OWNER})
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
    """Tags the rescheduled notice with the meeting and its new start."""

    def meeting_label(self) -> MultilingualText:
        return MultilingualText((("en-US", "Retro"),))

    def meeting_description(self, incident: Incident) -> MultilingualText:
        return MultilingualText((("en-US", incident.id),))

    def report_title(self) -> str:
        return "report"

    def scheduled_notice(self, meeting: ScheduledMeeting, *, recreated: bool, holidays_unavailable: bool) -> MultilingualText:
        return MultilingualText((("en-US", f"scheduled {meeting.id}"),))

    def rescheduled_notice(self, meeting: ScheduledMeeting) -> MultilingualText:
        return MultilingualText((("en-US", f"moved {meeting.id} to {meeting.start.isoformat()}"),))


def _incident(**fields: Any) -> Incident:
    reference = PostmortemMeetingReference(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id=MEETING_ID)
    defaults: dict[str, Any] = {"incident_commander": "U0IC", "operations_lead": "U0OPS", "postmortem_meeting": reference}
    return replace(incident_on(CHANNEL, "INC1"), **{**defaults, **fields})


def _meeting(start: datetime = BOOKED, attendees: tuple[str, ...] = ("ic@example.org", "guest@example.org")) -> ScheduledMeeting:
    return ScheduledMeeting(
        id=MEETING_ID,
        title="Retro / Rétro — Incident INC1",
        start=start,
        end=start + timedelta(minutes=30),
        status=MeetingStatus.CONFIRMED,
        url="https://calendar.example/meeting1",
        video_url=None,
        attendees=attendees,
    )


def _ports(
    incident: Incident | None = None,
    *,
    meeting: ScheduledMeeting | None = None,
    busy: Mapping[str, list[BusyInterval]] | None = None,
    holidays: InMemoryHolidayCalendar | None = None,
    archived: bool = False,
) -> SchedulePorts:
    incidents = InMemoryIncidentStore()
    if incident is not None:
        incidents.seed(incident)
    scheduler = InMemoryMeetingScheduler()
    seeded = meeting if meeting is not None else _meeting()
    scheduler.meetings[seeded.id] = seeded
    conversations = InMemoryIncidentConversation(
        tenant=CONVERSATION.tenant,
        open_ids=() if archived else (CHANNEL,),
        archived_ids=(CHANNEL,) if archived else (),
        members={CHANNEL: ("U0IC", "U0OPS", "U0BO")},
        people={account: SeededAccount(email) for account, email in EMAILS.items()},
    )
    return SchedulePorts(
        incidents=incidents,
        conversations=conversations,
        scheduler=scheduler,
        availability=InMemoryCalendarAvailability(busy=busy),
        holidays=holidays if holidays is not None else InMemoryHolidayCalendar(),
        attendees=InMemoryAttendeeDirectory(EMAILS),
        events=InMemoryPostmortemEventSink(),
    )


def _request(user_id: str = "U0IC", *, picked: datetime | None = None, replace_with: Invitees | None = None) -> RescheduleRequest:
    return RescheduleRequest(user_id=user_id, start_after_days=1, now=NOW, picked_start=picked, replace=replace_with)


async def _reschedule(ports: SchedulePorts, request: RescheduleRequest | None = None, **options: Any) -> Any:
    return await reschedule(
        ports,
        CONVERSATION,
        request or _request(),
        policy=POLICY,
        holiday_failure=options.get("holiday_failure", HolidayLookupFailure.PROCEED),
        texts=StubTexts(),
        roles=options.get("roles", ROLES),
    )


def _scheduler(ports: SchedulePorts) -> InMemoryMeetingScheduler:
    assert isinstance(ports.scheduler, InMemoryMeetingScheduler)
    return ports.scheduler


def _posts(ports: SchedulePorts) -> tuple[str, ...]:
    assert isinstance(ports.conversations, InMemoryIncidentConversation)
    return tuple(ports.conversations.posts_in(CONVERSATION))


def _sent(ports: SchedulePorts) -> list[Any]:
    assert isinstance(ports.events, InMemoryPostmortemEventSink)
    return ports.events.sent


def _nothing_changed(ports: SchedulePorts) -> None:
    assert _scheduler(ports).changes == []
    assert _posts(ports) == ()
    assert _sent(ports) == []


def _busy(start: datetime) -> list[BusyInterval]:
    return [BusyInterval(start=start, end=start + timedelta(minutes=30))]


async def test_a_conversation_without_an_incident_changes_nothing() -> None:
    ports = _ports()

    result = await _reschedule(ports)

    assert result.status is OperationStatus.NOT_FOUND
    _nothing_changed(ports)


async def test_a_person_without_an_allowed_role_is_refused_before_any_calendar_call() -> None:
    ports = _ports(_incident())
    _scheduler(ports).fail_with = OperationResult.transient_error("calendar down", "CALENDAR_DOWN")

    result = await _reschedule(ports, _request("U0STRANGER"))

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED
    _nothing_changed(ports)


async def test_the_roles_setting_decides_who_may_change_the_meeting() -> None:
    ports = _ports(_incident(postmortem_owner="U0BO"))

    result = await _reschedule(ports, _request("U0BO"), roles=frozenset({IncidentRole.INCIDENT_COMMANDER}))

    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED
    _nothing_changed(ports)


async def test_the_declarer_may_reschedule_when_nobody_holds_an_allowed_role() -> None:
    ports = _ports(_incident(incident_commander=None, operations_lead=None))

    result = await _reschedule(ports, _request("U0DECLARER"))

    assert result.is_success
    assert result.data.state is RescheduleState.RESCHEDULED


async def test_an_ended_meeting_is_never_patched() -> None:
    ports = _ports(_incident(), meeting=_meeting(NOW - timedelta(days=1)))

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.ENDED
    assert result.data.meeting is not None
    assert result.data.meeting.id == MEETING_ID
    _nothing_changed(ports)


async def test_a_meeting_gone_from_the_calendar_is_missing_and_never_patched() -> None:
    ports = _ports(_incident())
    await _scheduler(ports).delete(MEETING_ID)

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.MISSING
    _nothing_changed(ports)


async def test_an_incident_without_a_meeting_is_missing() -> None:
    ports = _ports(_incident(postmortem_meeting=None))

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.MISSING
    _nothing_changed(ports)


async def test_a_failed_calendar_read_is_returned_classified() -> None:
    ports = _ports(_incident())
    _scheduler(ports).fail_on["get"] = OperationResult.transient_error("calendar down", "CALENDAR_DOWN")

    result = await _reschedule(ports)

    assert result.status is OperationStatus.TRANSIENT_ERROR
    _nothing_changed(ports)


@pytest.mark.parametrize("picked", [NOW, NOW - timedelta(hours=1)], ids=["now", "past"])
async def test_a_picked_time_that_is_not_in_the_future_is_refused(picked: datetime) -> None:
    ports = _ports(_incident())

    result = await _reschedule(ports, _request(picked=picked))

    assert result.data.state is RescheduleState.PAST_TIME
    _nothing_changed(ports)


async def test_a_picked_time_moves_the_meeting_without_reading_any_calendar() -> None:
    ports = _ports(_incident())
    picked = datetime(2026, 12, 4, 21, 15, tzinfo=UTC)

    result = await _reschedule(ports, _request(picked=picked))

    assert result.data.state is RescheduleState.RESCHEDULED
    assert result.data.picked is True
    ((meeting_id, change),) = _scheduler(ports).changes
    assert meeting_id == MEETING_ID
    assert (change.start, change.end, change.time_zone) == (picked, picked + timedelta(minutes=30), "America/Toronto")
    assert change.attendees is None
    assert isinstance(ports.availability, InMemoryCalendarAvailability)
    assert ports.availability.queries == []


async def test_the_search_requires_every_role_holder_and_invites_the_events_other_people() -> None:
    ports = _ports(_incident(), busy={"ops@example.org": _busy(datetime(2026, 12, 2, 18, 30, tzinfo=UTC))})

    result = await _reschedule(ports)

    outcome = result.data
    assert outcome.state is RescheduleState.RESCHEDULED
    assert outcome.meeting.start == datetime(2026, 12, 2, 19, 0, tzinfo=UTC)
    assert outcome.previous_start == BOOKED
    assert outcome.not_invited == ("U0OPS",)
    ((_, change),) = _scheduler(ports).changes
    assert change.attendees is None
    assert _scheduler(ports).meetings[MEETING_ID].attendees == ("ic@example.org", "guest@example.org")


async def test_an_invitee_known_only_by_the_calendar_is_invited_never_required() -> None:
    always = [BusyInterval(start=NOW, end=NOW + timedelta(days=30))]
    ports = _ports(_incident(), busy={"guest@example.org": always})

    result = await _reschedule(ports)

    assert result.data.search.excluded_optional == (Attendee(None, "guest@example.org", False),)
    assert result.data.meeting.start == datetime(2026, 12, 2, 18, 30, tzinfo=UTC)


async def test_the_current_time_is_never_offered_again() -> None:
    ports = _ports(_incident())

    result = await _reschedule(ports)

    assert result.data.meeting.start == datetime(2026, 12, 2, 18, 30, tzinfo=UTC)


async def test_replaced_invitees_become_the_whole_list() -> None:
    ports = _ports(_incident())

    result = await _reschedule(ports, _request(replace_with=Invitees(required=("U0IC",), optional=("U0BO",))))

    assert result.data.state is RescheduleState.RESCHEDULED
    assert result.data.not_invited == ()
    ((_, change),) = _scheduler(ports).changes
    assert change.attendees == ("ic@example.org", "bo@example.org")


async def test_a_meeting_with_nobody_to_ask_has_no_slot() -> None:
    ports = _ports(_incident(incident_commander=None, operations_lead=None), meeting=_meeting(attendees=()))

    result = await _reschedule(ports, _request("U0DECLARER"))

    assert result.data.state is RescheduleState.NO_SLOT
    assert result.data.reason is NoSlotReason.NO_ATTENDEES
    _nothing_changed(ports)


async def test_a_role_holder_busy_throughout_blocks_the_move() -> None:
    always = [BusyInterval(start=NOW, end=NOW + timedelta(days=30))]
    ports = _ports(_incident(), busy={"ops@example.org": always})

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.NO_SLOT
    assert result.data.reason is NoSlotReason.REQUIRED_ALWAYS_BUSY
    _nothing_changed(ports)


async def test_unreadable_holidays_refuse_when_the_setting_says_so() -> None:
    failing = InMemoryHolidayCalendar(fail_with=OperationResult.transient_error("down", "HOLIDAYS_DOWN"))
    ports = _ports(_incident(), holidays=failing)

    result = await _reschedule(ports, holiday_failure=HolidayLookupFailure.REFUSE)

    assert result.data.state is RescheduleState.NO_SLOT
    assert result.data.reason is NoSlotReason.HOLIDAYS_UNAVAILABLE
    _nothing_changed(ports)


async def test_unreadable_holidays_proceed_and_say_so() -> None:
    failing = InMemoryHolidayCalendar(fail_with=OperationResult.transient_error("down", "HOLIDAYS_DOWN"))
    ports = _ports(_incident(), holidays=failing)

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.RESCHEDULED
    assert result.data.holidays_unavailable is True


async def test_a_failed_patch_is_returned_classified_with_nothing_else_written() -> None:
    ports = _ports(_incident())
    _scheduler(ports).fail_on["patch"] = OperationResult.transient_error("calendar down", "CALENDAR_DOWN")

    result = await _reschedule(ports)

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert _posts(ports) == ()
    assert _sent(ports) == []


async def test_a_meeting_deleted_before_the_patch_is_missing() -> None:
    ports = _ports(_incident())
    _scheduler(ports).fail_on["patch"] = OperationResult.error(
        status=OperationStatus.NOT_FOUND, message="gone", error_code=ErrorCode.NOT_FOUND
    )

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.MISSING
    assert _posts(ports) == ()
    assert _sent(ports) == []


class _ChangedAfterRead(InMemoryMeetingScheduler):
    """Changes the meeting by hand right after each read, as a second reschedule finishing first would."""

    async def get(self, meeting_id: str) -> OperationResult[ScheduledMeeting]:
        read = await super().get(meeting_id)
        if read.data is not None:
            self.edit_by_hand(meeting_id, title="Moved by someone else")
        return read


async def test_a_meeting_changed_after_the_read_is_not_patched_and_nothing_is_posted() -> None:
    ports = _ports(_incident())
    racing = _ChangedAfterRead()
    racing.meetings = _scheduler(ports).meetings
    racing.edit_by_hand(MEETING_ID)
    ports = replace(ports, scheduler=racing)

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.CHANGED
    assert racing.changes == []
    assert racing.meetings[MEETING_ID].title == "Moved by someone else"
    assert racing.meetings[MEETING_ID].start == BOOKED
    assert _posts(ports) == ()
    assert _sent(ports) == []


def _versioned_ports() -> SchedulePorts:
    return _ports(_incident(), meeting=replace(_meeting(), version='"shown"'))


async def test_a_meeting_at_another_version_than_the_one_shown_is_not_patched_posted_or_sent() -> None:
    ports = _versioned_ports()

    result = await _reschedule(ports, replace(_request(), seen_version='"older"'))

    assert result.data.state is RescheduleState.CHANGED
    assert _scheduler(ports).meetings[MEETING_ID].start == BOOKED
    _nothing_changed(ports)


async def test_a_meeting_at_the_version_shown_is_moved_with_that_version_as_the_precondition() -> None:
    ports = _versioned_ports()
    sent_versions: list[str | None] = []
    scheduler = _scheduler(ports)
    patch = scheduler.patch

    async def recording_patch(meeting_id: str, change: Any, *, if_version: str | None = None) -> Any:
        sent_versions.append(if_version)
        return await patch(meeting_id, change, if_version=if_version)

    scheduler.patch = recording_patch  # type: ignore[method-assign]

    result = await _reschedule(ports, replace(_request(), seen_version='"shown"'))

    assert result.data.state is RescheduleState.RESCHEDULED
    assert sent_versions == ['"shown"']


async def test_a_request_without_a_shown_version_patches_at_the_version_read() -> None:
    ports = _versioned_ports()
    sent_versions: list[str | None] = []
    scheduler = _scheduler(ports)
    patch = scheduler.patch

    async def recording_patch(meeting_id: str, change: Any, *, if_version: str | None = None) -> Any:
        sent_versions.append(if_version)
        return await patch(meeting_id, change, if_version=if_version)

    scheduler.patch = recording_patch  # type: ignore[method-assign]

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.RESCHEDULED
    assert sent_versions == ['"shown"']


async def test_a_move_posts_one_notice_and_sends_one_rescheduled_event() -> None:
    ports = _ports(_incident())

    result = await _reschedule(ports)

    moved = result.data.meeting.start
    assert moved == datetime(2026, 12, 2, 18, 30, tzinfo=UTC)
    assert result.data.notice_posted is True
    assert _posts(ports) == (f"moved {MEETING_ID} to {moved.isoformat()}",)
    assert _sent(ports) == [
        MeetingRescheduledEvent(
            incident_id="INC1",
            conversation_id=CHANNEL,
            user_id="U0IC",
            meeting_id=MEETING_ID,
            previous_start=BOOKED,
            start=moved,
            at=NOW,
        )
    ]


async def test_an_archived_channel_gets_no_notice_but_the_event_is_sent() -> None:
    ports = _ports(_incident(), archived=True)

    result = await _reschedule(ports)

    assert result.data.state is RescheduleState.RESCHEDULED
    assert result.data.notice_posted is False
    assert _posts(ports) == ()
    assert len(_sent(ports)) == 1


async def _prepare(ports: SchedulePorts, user_id: str = "U0IC") -> Any:
    return await prepare_reschedule(ports, CONVERSATION, user_id=user_id, roles=ROLES, now=NOW)


async def test_the_prefill_is_role_checked_before_any_calendar_call() -> None:
    ports = _ports(_incident())
    _scheduler(ports).fail_with = OperationResult.transient_error("calendar down", "CALENDAR_DOWN")

    result = await _prepare(ports, "U0STRANGER")

    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED


async def test_the_prefill_requires_the_role_holders_invites_the_others_and_names_calendar_only_invitees() -> None:
    ports = _ports(_incident())

    result = await _prepare(ports)

    assert result.is_success
    prefill = result.data
    assert prefill.state is MeetingState.UPCOMING
    assert prefill.meeting.id == MEETING_ID
    assert (prefill.required, prefill.optional) == (("U0IC", "U0OPS"), ("U0BO",))
    assert prefill.calendar_only == ("guest@example.org",)


async def test_an_address_matches_a_picked_person_whatever_its_case() -> None:
    ports = _ports(_incident(), meeting=_meeting(attendees=("IC@Example.org", "bo@example.org")))

    result = await _prepare(ports)

    assert result.data.calendar_only == ()


@pytest.mark.parametrize(
    ("meeting", "state"),
    [(_meeting(NOW - timedelta(days=1)), MeetingState.ENDED), (_meeting(), MeetingState.MISSING)],
)
async def test_a_meeting_that_is_not_upcoming_has_no_prefill(meeting: ScheduledMeeting, state: MeetingState) -> None:
    ports = _ports(_incident(), meeting=meeting)
    if state is MeetingState.MISSING:
        await _scheduler(ports).delete(MEETING_ID)

    result = await _prepare(ports)

    assert result.data.state is state
    assert (result.data.required, result.data.optional, result.data.calendar_only) == ((), (), ())


async def test_a_failed_calendar_read_fails_the_prefill() -> None:
    ports = _ports(_incident())
    _scheduler(ports).fail_with = OperationResult.transient_error("calendar down", "CALENDAR_DOWN")

    result = await _prepare(ports)

    assert result.error_code == "CALENDAR_DOWN"


async def test_the_current_meeting_is_read_through_the_conversations_incident() -> None:
    ports = _ports(_incident())

    result = await current_meeting(ports, CONVERSATION, now=NOW)

    assert (result.data.state, result.data.meeting.id) == (MeetingState.UPCOMING, MEETING_ID)
    assert (await current_meeting(_ports(), CONVERSATION, now=NOW)).status is OperationStatus.NOT_FOUND
