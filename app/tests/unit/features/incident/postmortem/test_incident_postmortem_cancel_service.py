"""Cancelling the postmortem meeting through the cancel service, over the in-memory fakes.

Every port is its in-memory fake, and the wording is a stub that tags the notice, so
assertions read what was deleted, what the record still names, and what was posted and
sent. ``now`` is Tuesday 1 December 2026 at 12:00Z and the meeting starts the next day.

The assertions pin these rules:
- The role check runs before any calendar call; a failing calendar shows it.
- Only the meeting the person confirmed is deleted: when the record names another, or
  none, nothing is.
- The deletion applies only to the meeting as it was read: one changed in the calendar
  meanwhile stays.
- A cancel carrying the version the person was shown deletes only a meeting still at it, and sends it as the
  deletion's precondition; without one it deletes at the version read.
- An ended meeting is never deleted, and one gone from the calendar is an outcome.
- The meeting is deleted first, then its reference removed by compare-and-set; the
  notice and one cancelled event follow the deletion, whatever the reference write did.
- A failed deletion changes nothing.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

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
)
from features.incident.core.api import MeetingStatus, PostmortemMeetingReference, ReferenceKind, ScheduledMeeting
from features.incident.postmortem.adapters.in_memory import (
    InMemoryAttendeeDirectory,
    InMemoryHolidayCalendar,
    InMemoryPostmortemEventSink,
)
from features.incident.postmortem.interfaces import MeetingCancelledEvent
from features.incident.postmortem.service.meeting import CancelRequest, CancelState, cancel
from features.incident.postmortem.service.schedule import SchedulePorts
from tests.factories.incident import GOOGLE_TENANT, incident_on, slack_conversation

pytestmark = pytest.mark.unit

CHANNEL = "C0INC"
CONVERSATION = slack_conversation(CHANNEL)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
START = datetime(2026, 12, 2, 18, 0, tzinfo=UTC)
MEETING_ID = "meeting1"
ROLES = (IncidentRole.INCIDENT_COMMANDER, IncidentRole.POSTMORTEM_OWNER)


class StubTexts:
    """Tags the cancelled notice with the meeting's start."""

    def cancelled_notice(self, meeting: ScheduledMeeting) -> MultilingualText:
        return MultilingualText((("en-US", f"cancelled {meeting.start.isoformat()}"),))


class UnpostableConversation(InMemoryIncidentConversation):
    """A writable conversation whose posts all fail."""

    async def post(self, *args: Any, **kwargs: Any) -> OperationResult[Any]:
        return OperationResult.transient_error("slack down", "SLACK_DOWN")


class RacingScheduler(InMemoryMeetingScheduler):
    """Once it deleted the meeting, the record names ``rival``: another schedule booked before the cancel's own write."""

    def __init__(self, store: InMemoryIncidentStore, rival: PostmortemMeetingReference) -> None:
        super().__init__()
        self._store = store
        self._rival = rival

    async def delete(self, meeting_id: str, *, if_version: str | None = None) -> OperationResult[None]:
        deleted = await super().delete(meeting_id, if_version=if_version)
        await self._store.set_reference("INC1", ReferenceKind.POSTMORTEM_MEETING, self._rival)
        return deleted


def _reference(vendor_id: str = MEETING_ID) -> PostmortemMeetingReference:
    return PostmortemMeetingReference(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id=vendor_id)


def _meeting(start: datetime = START) -> ScheduledMeeting:
    return ScheduledMeeting(
        id=MEETING_ID,
        title="Retro",
        start=start,
        end=start + timedelta(minutes=30),
        status=MeetingStatus.CONFIRMED,
        url="https://calendar.example/meeting1",
        video_url=None,
        attendees=("ic@example.org",),
        version='"read"',
    )


def _ports(
    *,
    reference: PostmortemMeetingReference | None = None,
    meeting: ScheduledMeeting | None = None,
    conversations: InMemoryIncidentConversation | None = None,
) -> SchedulePorts:
    incidents = InMemoryIncidentStore()
    incidents.seed(
        replace(
            incident_on(CHANNEL, "INC1"),
            incident_commander="U0IC",
            postmortem_meeting=reference if reference is not None else _reference(),
        )
    )
    scheduler = InMemoryMeetingScheduler()
    booked = meeting if meeting is not None else _meeting()
    scheduler.meetings[booked.id] = booked
    return SchedulePorts(
        incidents=incidents,
        conversations=conversations or InMemoryIncidentConversation(tenant=CONVERSATION.tenant, open_ids=(CHANNEL,)),
        scheduler=scheduler,
        availability=InMemoryCalendarAvailability(),
        holidays=InMemoryHolidayCalendar(),
        attendees=InMemoryAttendeeDirectory({}),
        events=InMemoryPostmortemEventSink(),
    )


async def _cancel(ports: SchedulePorts, user_id: str = "U0IC", seen_version: str | None = None) -> Any:
    request = CancelRequest(user_id=user_id, meeting_id=MEETING_ID, now=NOW, seen_version=seen_version)
    return await cancel(ports, CONVERSATION, request, texts=StubTexts(), roles=ROLES)  # type: ignore[arg-type]


def _scheduler(ports: SchedulePorts) -> InMemoryMeetingScheduler:
    assert isinstance(ports.scheduler, InMemoryMeetingScheduler)
    return ports.scheduler


def _posts(ports: SchedulePorts) -> list[Any]:
    assert isinstance(ports.conversations, InMemoryIncidentConversation)
    return list(ports.conversations.posts_in(CONVERSATION))


def _sent(ports: SchedulePorts) -> list[Any]:
    assert isinstance(ports.events, InMemoryPostmortemEventSink)
    return ports.events.sent


async def _stored_id(ports: SchedulePorts) -> str | None:
    incident = (await ports.incidents.get("INC1")).data
    assert incident is not None
    return incident.postmortem_meeting.vendor_id if incident.postmortem_meeting is not None else None


async def _assert_untouched(ports: SchedulePorts) -> None:
    assert _scheduler(ports).deletions == []
    assert (_posts(ports), _sent(ports)) == ([], [])


async def test_a_cancel_deletes_the_meeting_clears_the_reference_posts_and_sends_one_event() -> None:
    ports = _ports()

    result = await _cancel(ports)

    assert result.is_success
    assert result.data.state is CancelState.CANCELLED
    assert result.data.meeting == _meeting()
    assert result.data.notice_posted is True
    assert _scheduler(ports).deletions == [MEETING_ID]
    assert await _stored_id(ports) is None
    assert _posts(ports) == [f"cancelled {START.isoformat()}"]
    assert _sent(ports) == [
        MeetingCancelledEvent(incident_id="INC1", conversation_id=CHANNEL, user_id="U0IC", meeting_id=MEETING_ID, at=NOW)
    ]


async def test_a_person_without_a_role_is_refused_before_the_calendar_is_called() -> None:
    ports = _ports()
    _scheduler(ports).fail_with = OperationResult.transient_error("calendar down", "503")

    result = await _cancel(ports, "U0STRANGER")

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED
    assert await _stored_id(ports) == MEETING_ID
    await _assert_untouched(ports)


async def test_a_conversation_without_an_incident_is_the_stores_refusal() -> None:
    ports = replace(_ports(), incidents=InMemoryIncidentStore())

    result = await _cancel(ports)

    assert result.error_code == ErrorCode.NOT_AN_INCIDENT


async def test_an_ended_meeting_is_never_deleted() -> None:
    ports = _ports(meeting=_meeting(NOW - timedelta(minutes=30)))

    result = await _cancel(ports)

    assert result.data.state is CancelState.ENDED
    assert await _stored_id(ports) == MEETING_ID
    await _assert_untouched(ports)


async def test_a_meeting_gone_from_the_calendar_is_missing_and_nothing_is_posted() -> None:
    ports = _ports()
    del _scheduler(ports).meetings[MEETING_ID]

    result = await _cancel(ports)

    assert result.data.state is CancelState.MISSING
    await _assert_untouched(ports)


async def test_a_record_that_names_no_meeting_any_more_is_missing() -> None:
    """Somebody else cancelled it while the view was open."""
    ports = _ports()
    await ports.incidents.replace_reference("INC1", ReferenceKind.POSTMORTEM_MEETING, None, expected_vendor_id=MEETING_ID)

    result = await _cancel(ports)

    assert result.data.state is CancelState.MISSING
    await _assert_untouched(ports)


async def test_a_meeting_booked_since_the_view_opened_is_never_the_one_deleted() -> None:
    ports = _ports(reference=_reference("meeting2"))

    result = await _cancel(ports)

    assert result.data.state is CancelState.CHANGED
    assert await _stored_id(ports) == "meeting2"
    await _assert_untouched(ports)


@pytest.mark.parametrize("operation", ["get", "delete"])
async def test_a_failed_calendar_call_leaves_the_record_and_tells_nobody(operation: str) -> None:
    ports = _ports()
    _scheduler(ports).fail_on[operation] = OperationResult.transient_error("calendar down", "503")

    result = await _cancel(ports)

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert await _stored_id(ports) == MEETING_ID
    await _assert_untouched(ports)


async def test_a_meeting_unknown_to_the_calendar_at_the_deletion_is_missing() -> None:
    ports = _ports()
    _scheduler(ports).fail_on["delete"] = OperationResult.error(OperationStatus.NOT_FOUND, "gone", error_code=ErrorCode.NOT_FOUND)

    result = await _cancel(ports)

    assert result.data.state is CancelState.MISSING
    await _assert_untouched(ports)


async def test_a_meeting_moved_in_the_calendar_after_it_was_read_is_not_deleted() -> None:
    """A hand edit to a past time lands between the cancel's read and its deletion: an ended meeting is never deleted."""
    ports = _ports()
    scheduler = _scheduler(ports)
    read = scheduler.get

    async def get_then_moved(meeting_id: str) -> OperationResult[ScheduledMeeting]:
        answer = await read(meeting_id)
        scheduler.edit_by_hand(meeting_id, start=NOW - timedelta(days=1), end=NOW - timedelta(hours=23))
        return answer

    scheduler.get = get_then_moved  # type: ignore[method-assign]

    result = await _cancel(ports)

    assert result.data.state is CancelState.CHANGED
    assert MEETING_ID in scheduler.meetings
    assert await _stored_id(ports) == MEETING_ID
    await _assert_untouched(ports)


async def test_a_meeting_at_another_version_than_the_one_shown_is_not_deleted_posted_or_sent() -> None:
    ports = _ports()

    result = await _cancel(ports, seen_version='"older"')

    assert result.data.state is CancelState.CHANGED
    assert MEETING_ID in _scheduler(ports).meetings
    assert await _stored_id(ports) == MEETING_ID
    await _assert_untouched(ports)


async def test_a_meeting_at_the_version_shown_is_deleted_with_that_version_as_the_precondition() -> None:
    ports = _ports()
    scheduler = _scheduler(ports)
    sent_versions: list[str | None] = []
    delete = scheduler.delete

    async def recording_delete(meeting_id: str, *, if_version: str | None = None) -> OperationResult[None]:
        sent_versions.append(if_version)
        return await delete(meeting_id, if_version=if_version)

    scheduler.delete = recording_delete  # type: ignore[method-assign]

    result = await _cancel(ports, seen_version='"read"')

    assert result.data.state is CancelState.CANCELLED
    assert sent_versions == ['"read"']
    assert scheduler.meetings == {}


async def test_a_cancel_without_a_shown_version_deletes_at_the_version_read() -> None:
    ports = _ports()
    scheduler = _scheduler(ports)
    sent_versions: list[str | None] = []
    delete = scheduler.delete

    async def recording_delete(meeting_id: str, *, if_version: str | None = None) -> OperationResult[None]:
        sent_versions.append(if_version)
        return await delete(meeting_id, if_version=if_version)

    scheduler.delete = recording_delete  # type: ignore[method-assign]

    result = await _cancel(ports)

    assert result.data.state is CancelState.CANCELLED
    assert sent_versions == ['"read"']


async def test_a_meeting_booked_during_the_cancel_keeps_its_reference() -> None:
    ports = _ports()
    assert isinstance(ports.incidents, InMemoryIncidentStore)
    scheduler = RacingScheduler(ports.incidents, _reference("meeting2"))
    scheduler.meetings[MEETING_ID] = _meeting()
    ports = replace(ports, scheduler=scheduler)

    with capture_logs() as logs:
        result = await _cancel(ports)

    assert result.data.state is CancelState.CANCELLED
    assert await _stored_id(ports) == "meeting2"
    assert (len(_posts(ports)), len(_sent(ports))) == (1, 1)
    [failed] = [log for log in logs if log["event"] == "postmortem_meeting_reference_not_removed"]
    assert (failed["log_level"], failed["error_code"]) == ("warning", ErrorCode.INCIDENT_RECORD_CONFLICT)


async def test_a_failed_notice_is_reported_and_the_cancel_stands() -> None:
    ports = _ports(conversations=UnpostableConversation(tenant=CONVERSATION.tenant, open_ids=(CHANNEL,)))

    result = await _cancel(ports)

    assert result.data.state is CancelState.CANCELLED
    assert result.data.notice_posted is False
    assert await _stored_id(ports) is None
    assert len(_sent(ports)) == 1
