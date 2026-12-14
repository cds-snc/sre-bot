"""Schedule the postmortem meeting: one upcoming meeting per incident, on the first slot the rules allow.

``schedule`` serves the schedule view's submission. It finds the conversation's
incident (a refusal books nothing). An incident whose meeting is upcoming (until its end)
is shown that meeting and nothing is booked: this service never changes a meeting. Once
the meeting has ended, booking again is a follow-up, which needs one of the roles that
may change a meeting (``check_incident_role``, before any search); it replaces the
reference and leaves the ended meeting on the calendar. A first booking, one after a
cancel and one replacing a meeting deleted outside the bot are open to anyone.

The booking key is derived, never stored: ``booking_key`` names the meeting before (the
one the record names, or none), and the booking moves on from a key whose meeting was
deleted or has ended to the key naming that meeting, up to ``max_meetings`` keys
(``_book``). Retries therefore reach the same key.

Once the incident may have a new meeting, the attendees' emails are resolved, the holidays of every
year the search spans are read (a failure proceeds without them or refuses, as the
setting says), the calendars are read once for the whole search, and the domain
picks the slot. The writes then run in a fixed order: the meeting (the commit
point), the incident's reference to it, the channel notice when the conversation is
writable, and one scheduled event. The reference is written by compare-and-set on the
meeting id the schedule read (none for a first booking). When another booking wrote a
different meeting meanwhile, the meeting just booked would be tracked by nothing: a new
one is deleted (its invitees get the cancellation; a failed delete is logged at error
with its id), a replayed one is left, and the person is shown the meeting the record now
names, with no notice and no event (decisions/reliability.md, compensation). Any other
failed reference write or notice is logged and never undoes the booking. After a failed
reference write the next schedule replays the
same key and gets the same meeting back, marked replayed: it writes the reference again
and shows the meeting, and posts no second notice and sends no second event (one of each
per booked meeting). A notice that was not posted is reported to the person through
``notice_posted`` and not retried: a later schedule shows the meeting and posts nothing.

``prepare_schedule`` fills the view's two pickers (``default_pickers``, shared with the
reschedule view), and ``preview`` names who cannot
be counted on before the person submits. ``role_holders`` and the reads, the notice
and the failure helpers below are shared with the reschedule (service/meeting.py).
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from typing import Any

import structlog

from contracts.languages import MultilingualText
from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.api import (
    AttendeeBusy,
    CalendarAvailability,
    ConversationReference,
    Incident,
    IncidentConversation,
    IncidentStore,
    MeetingAttachment,
    MeetingBooking,
    MeetingRequest,
    MeetingScheduler,
    PostmortemMeetingReference,
    ReferenceKind,
    ScheduledMeeting,
    check_incident_role,
    conversation_is_writable,
    find_incident_for_conversation,
)
from features.incident.postmortem.domain import (
    Attendee,
    AttendeeOverview,
    HolidayLookupFailure,
    NoSlotReason,
    Slot,
    SlotPolicy,
    SlotSearch,
    attendee_list,
    attendee_overview,
    candidate_slots,
    find_slot,
    search_start_date,
    search_years,
)
from features.incident.postmortem.interfaces import (
    AttendeeDirectory,
    HolidayCalendar,
    MeetingScheduledEvent,
    PostmortemEventSink,
    ScheduleTexts,
)

logger = structlog.get_logger()


class ScheduleState(StrEnum):
    """What a schedule did."""

    BOOKED = "booked"
    RECREATED = "recreated"
    ALREADY_SCHEDULED = "already_scheduled"
    NO_SLOT = "no_slot"
    LIMIT_REACHED = "limit_reached"


@dataclass(frozen=True)
class SchedulePorts:
    """The ports a schedule reads and writes through."""

    incidents: IncidentStore
    conversations: IncidentConversation
    scheduler: MeetingScheduler
    availability: CalendarAvailability
    holidays: HolidayCalendar
    attendees: AttendeeDirectory
    events: PostmortemEventSink


@dataclass(frozen=True)
class ScheduleRequest:
    """The schedule view's submission: who asked, the two attendee sets and when the search starts."""

    user_id: str
    required: tuple[str, ...]
    optional: tuple[str, ...]
    start_after_days: int
    now: datetime


@dataclass(frozen=True)
class ScheduleOutcome:
    """A schedule's outcome: the meeting (booked, recreated or existing) or why there is none.

    Attributes:
        state: What the schedule did.
        meeting: The meeting booked, recreated or found; ``None`` with no slot or at the limit.
        search: The slot search with the people to name; ``None`` for an existing meeting.
        reason: Why nothing was booked, with ``NO_SLOT``.
        holidays_unavailable: The search ran without holidays because they could not be read.
        previous_meeting_id: The meeting deleted outside the bot that a recreated one replaces.
        notice_posted: Whether the channel notice was posted.
    """

    state: ScheduleState
    meeting: ScheduledMeeting | None = None
    search: SlotSearch | None = None
    reason: NoSlotReason | None = None
    holidays_unavailable: bool = False
    previous_meeting_id: str | None = None
    notice_posted: bool = False


@dataclass(frozen=True)
class SchedulePrefill:
    """The schedule view's defaults: the incident, the required and the optional attendees."""

    incident: Incident
    required: tuple[str, ...]
    optional: tuple[str, ...]


def role_holders(incident: Incident) -> tuple[str, ...]:
    """The incident's commander, operations lead and postmortem owner, each once: who must attend by default."""
    holders = (incident.incident_commander, incident.operations_lead, incident.postmortem_owner)
    return tuple(dict.fromkeys(holder for holder in holders if holder))


def booking_key(incident_id: str, after: str | None) -> str:
    """The booking key of the incident's meeting after the one with id ``after``, or of its first: stable across retries."""
    return f"{incident_id}:postmortem:first" if after is None else f"{incident_id}:postmortem:after:{after}"


def has_ended(meeting: ScheduledMeeting, now: datetime) -> bool:
    """Whether the meeting is over: from its end time on, so one in progress has not ended."""
    return meeting.end <= now


async def prepare_schedule(
    incidents: IncidentStore, conversations: IncidentConversation, conversation: ConversationReference, *, opener: str
) -> OperationResult[SchedulePrefill]:
    """Default the required attendees to the incident's role holders (or ``opener``) and the optional to the other members.

    A conversation without an incident is the store's refusal. Members that cannot be
    read leave the optional set empty, logged at warning: the picker still works.
    """
    found = await find_incident_for_conversation(incidents, conversation)
    if not found.is_success or found.data is None:
        return as_failure(found)
    incident = found.data
    required, optional = await default_pickers(conversations, conversation, incident, opener=opener)
    return OperationResult.success(SchedulePrefill(incident=incident, required=required, optional=optional))


async def default_pickers(
    conversations: IncidentConversation, conversation: ConversationReference, incident: Incident, *, opener: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The pickers' defaults: the role holders (or ``opener``) must attend, the conversation's other members are invited.

    Members that cannot be read leave the invited set empty, logged at warning.
    """
    required = role_holders(incident) or (opener,)
    members = await conversations.members(conversation)
    if not members.is_success or members.data is None:
        logger.warning("postmortem_members_unreadable", incident_id=incident.id, error_code=members.error_code)
    optional = tuple(member for member in members.data or () if member not in required)
    return required, optional


async def preview(
    ports: SchedulePorts,
    conversation: ConversationReference,
    *,
    required: tuple[str, ...],
    optional: tuple[str, ...],
    policy: SlotPolicy,
    now: datetime,
    start_after_days: int,
) -> OperationResult[AttendeeOverview]:
    """Name who is busy at every candidate and whose calendar is unknown, before the person submits.

    Holidays are not read: the warning is about people, and a holiday removes a day for everyone.
    """
    attendees = await read_attendees(ports, conversation, required, optional)
    if isinstance(attendees, OperationResult):
        return as_failure(attendees)
    candidates = candidate_slots(policy, search_start_date(policy, now, start_after_days), frozenset(), now=now)
    busy = await read_busy(ports, attendees, candidates)
    if not busy.is_success or busy.data is None:
        return as_failure(busy)
    return OperationResult.success(attendee_overview(attendees, busy.data, candidates))


async def schedule(
    ports: SchedulePorts,
    conversation: ConversationReference,
    request: ScheduleRequest,
    *,
    policy: SlotPolicy,
    holiday_failure: HolidayLookupFailure,
    texts: ScheduleTexts,
    meeting_tenant: str,
    roles: Collection[IncidentRole],
    max_meetings: int,
) -> OperationResult[ScheduleOutcome]:
    """Book the incident's postmortem meeting, show the upcoming one, or say why there is none.

    Args:
        ports: The ports read and written.
        conversation: The incident's conversation the view was opened from.
        request: The submission.
        policy: The search policy ([incident_postmortem] settings).
        holiday_failure: What a failed holiday read does.
        texts: The meeting's and the notice's wording.
        meeting_tenant: The calendar system's tenant, stored in the meeting reference.
        roles: The incident roles that may book a follow-up ([incident_postmortem] meeting_change_roles).
        max_meetings: The booking keys tried before refusing ([incident_postmortem] max_meetings).

    Returns:
        The outcome; the store's refusal, the role refusal of a follow-up
        (``INCIDENT_ROLE_REQUIRED``), a failed meeting or calendar read, or a failed
        booking as their classified results, with nothing written.
    """
    found = await find_incident_for_conversation(ports.incidents, conversation)
    if not found.is_success or found.data is None:
        return as_failure(found)
    incident = found.data

    after: str | None = None
    previous: str | None = None
    if incident.postmortem_meeting is not None:
        after = incident.postmortem_meeting.vendor_id
        existing = await ports.scheduler.get(after)
        if existing.is_success and existing.data is not None:
            if not has_ended(existing.data, request.now):
                return OperationResult.success(ScheduleOutcome(state=ScheduleState.ALREADY_SCHEDULED, meeting=existing.data))
            allowed = check_incident_role(incident, request.user_id, roles)
            if not allowed.is_success:
                return as_failure(allowed)
        elif existing.status is OperationStatus.NOT_FOUND:
            previous = after
        else:
            return as_failure(existing)

    attendees = await read_attendees(ports, conversation, request.required, request.optional)
    if isinstance(attendees, OperationResult):
        return as_failure(attendees)

    first = search_start_date(policy, request.now, request.start_after_days)
    holidays = await read_holidays(ports, incident, policy, first)
    holidays_unavailable = holidays is None
    if holidays is None and holiday_failure is HolidayLookupFailure.REFUSE:
        return OperationResult.success(
            ScheduleOutcome(state=ScheduleState.NO_SLOT, reason=NoSlotReason.HOLIDAYS_UNAVAILABLE, holidays_unavailable=True)
        )
    candidates = candidate_slots(policy, first, holidays or frozenset(), now=request.now)
    busy = await read_busy(ports, attendees, candidates)
    if not busy.is_success or busy.data is None:
        return as_failure(busy)
    search = find_slot(policy, attendees, busy.data, candidates)
    if search.slot is None:
        return OperationResult.success(
            ScheduleOutcome(
                state=ScheduleState.NO_SLOT, search=search, reason=search.reason, holidays_unavailable=holidays_unavailable
            )
        )

    meeting_request = _meeting_request(incident, attendees, search.slot, policy, texts, booking_key(incident.id, after))
    booked = await _book(ports.scheduler, meeting_request, incident.id, now=request.now, max_meetings=max_meetings)
    if booked is None:
        return OperationResult.success(ScheduleOutcome(state=ScheduleState.LIMIT_REACHED))
    if not booked.is_success or booked.data is None:
        return as_failure(booked)
    meeting = booked.data.meeting

    winner = await _write_reference(ports, incident, meeting, meeting_tenant)
    if winner is not None:
        return await _superseded(ports, winner, meeting, replayed=booked.data.replayed)
    if booked.data.replayed:
        logger.info("postmortem_meeting_replayed", incident_id=incident.id, meeting_id=meeting.id)
        return OperationResult.success(ScheduleOutcome(state=ScheduleState.ALREADY_SCHEDULED, meeting=meeting))
    recreated = previous is not None
    notice = texts.scheduled_notice(meeting, recreated=recreated, holidays_unavailable=holidays_unavailable)
    notice_posted = await post_notice(ports, incident, conversation, notice)
    await ports.events.send_meeting_scheduled(
        MeetingScheduledEvent(
            incident_id=incident.id,
            conversation_id=conversation.vendor_id,
            user_id=request.user_id,
            meeting_id=meeting.id,
            at=request.now,
        )
    )
    if recreated:
        logger.info("postmortem_meeting_recreated", incident_id=incident.id, meeting_id=meeting.id, previous_meeting_id=previous)
    else:
        logger.info("postmortem_meeting_booked", incident_id=incident.id, meeting_id=meeting.id)
    return OperationResult.success(
        ScheduleOutcome(
            state=ScheduleState.RECREATED if recreated else ScheduleState.BOOKED,
            meeting=meeting,
            search=search,
            holidays_unavailable=holidays_unavailable,
            previous_meeting_id=previous,
            notice_posted=notice_posted,
        )
    )


async def _book(
    scheduler: MeetingScheduler, request: MeetingRequest, incident_id: str, *, now: datetime, max_meetings: int
) -> OperationResult[MeetingBooking] | None:
    """Book under the request's key, or under the first later key that is free; ``None`` when ``max_meetings`` keys are used.

    A key is used when its meeting was deleted (a permanent NOT_FOUND; a calendar that is
    not there is a NOT_FOUND status and a failure) or when it answers a meeting that has
    ended. The next key names that meeting, so every booking follows the same chain.
    """
    for _ in range(max_meetings):
        booked = await scheduler.create(request)
        deleted = booked.status is OperationStatus.PERMANENT_ERROR and booked.error_code == ErrorCode.NOT_FOUND
        ended = booked.is_success and booked.data is not None and booked.data.replayed and has_ended(booked.data.meeting, now)
        if not deleted and not ended:
            return booked
        used = scheduler.meeting_id(request.idempotency_key)
        logger.info("postmortem_booking_key_passed", incident_id=incident_id, meeting_id=used, ended=ended)
        request = replace(request, idempotency_key=booking_key(incident_id, used))
    logger.warning("postmortem_meeting_limit_reached", incident_id=incident_id, max_meetings=max_meetings)
    return None


async def read_attendees(
    ports: SchedulePorts, conversation: ConversationReference, required: tuple[str, ...], optional: tuple[str, ...]
) -> tuple[Attendee, ...] | OperationResult[Mapping[str, str | None]]:
    """The attendees with their emails, or the directory's failed read."""
    accounts = tuple(dict.fromkeys(required + optional))
    emails = await ports.attendees.emails_for(conversation, accounts)
    if not emails.is_success or emails.data is None:
        return emails
    return attendee_list(required=required, optional=optional, emails=emails.data)


async def read_holidays(ports: SchedulePorts, incident: Incident, policy: SlotPolicy, first: date) -> frozenset[date] | None:
    """The observed holidays of every year the search spans; ``None`` when they could not be read (logged at warning)."""
    read = await ports.holidays.observed_federal_holidays(search_years(policy, first))
    if read.is_success and read.data is not None:
        return read.data
    logger.warning("holiday_lookup_failed", incident_id=incident.id, error_code=read.error_code)
    return None


async def read_busy(
    ports: SchedulePorts, attendees: tuple[Attendee, ...], candidates: tuple[Slot, ...]
) -> OperationResult[Mapping[str, AttendeeBusy]]:
    """One availability read for the whole search; nobody to read (or no candidate) is an empty answer without a call."""
    emails = tuple(attendee.email for attendee in attendees if attendee.email)
    if not emails or not candidates:
        return OperationResult.success({})
    return await ports.availability.busy_periods(emails, candidates[0].start, candidates[-1].end)


def _meeting_request(
    incident: Incident, attendees: tuple[Attendee, ...], slot: Slot, policy: SlotPolicy, texts: ScheduleTexts, key: str
) -> MeetingRequest:
    report_url = incident.report.url if incident.report is not None else None
    return MeetingRequest(
        title=incident.title,
        label=texts.meeting_label(),
        description=texts.meeting_description(incident),
        start=slot.start,
        end=slot.end,
        time_zone=policy.time_zone,
        attendees=tuple(attendee.email for attendee in attendees if attendee.email),
        idempotency_key=key,
        attachments=(MeetingAttachment(title=texts.report_title(), url=report_url),) if report_url else (),
    )


async def _write_reference(ports: SchedulePorts, incident: Incident, meeting: ScheduledMeeting, tenant: str) -> Incident | None:
    """Write the reference expecting the meeting id read; the incident as re-read when another meeting won, else ``None``.

    A failure that leaves the record naming the meeting read (a record that cannot take
    the write, or a failed store call) is logged at warning and the booking stands.
    """
    read = incident.postmortem_meeting.vendor_id if incident.postmortem_meeting is not None else None
    reference = PostmortemMeetingReference(system=WorkplaceSystem.GOOGLE, tenant=tenant, vendor_id=meeting.id, url=meeting.url)
    written = await ports.incidents.replace_reference(
        incident.id, ReferenceKind.POSTMORTEM_MEETING, reference, expected_vendor_id=read
    )
    if written.is_success:
        return None
    if written.error_code == ErrorCode.INCIDENT_RECORD_CONFLICT:
        current = await ports.incidents.get(incident.id)
        if current.is_success and current.data is not None:
            stored = current.data.postmortem_meeting
            if (stored.vendor_id if stored is not None else None) != read:
                return current.data
    logger.warning(
        "postmortem_meeting_reference_failed", incident_id=incident.id, meeting_id=meeting.id, error_code=written.error_code
    )
    return None


async def _superseded(
    ports: SchedulePorts, incident: Incident, lost: ScheduledMeeting, *, replayed: bool
) -> OperationResult[ScheduleOutcome]:
    """Undo a new booking another meeting won over, then show the meeting the record names."""
    current = incident.postmortem_meeting
    current_id = current.vendor_id if current is not None else None
    if not replayed:
        deleted = await ports.scheduler.delete(lost.id)
        if not deleted.is_success:
            logger.error(
                "postmortem_meeting_superseded_delete_failed",
                incident_id=incident.id,
                meeting_id=lost.id,
                current_meeting_id=current_id,
                error_code=deleted.error_code,
            )
    logger.info(
        "postmortem_meeting_superseded",
        incident_id=incident.id,
        meeting_id=lost.id,
        current_meeting_id=current_id,
        replayed=replayed,
    )
    if current is None:
        return OperationResult.permanent_error(
            "the incident's meeting was removed while booking", ErrorCode.INCIDENT_RECORD_CONFLICT
        )
    shown = await ports.scheduler.get(current.vendor_id)
    if not shown.is_success or shown.data is None:
        return as_failure(shown)
    return OperationResult.success(ScheduleOutcome(state=ScheduleState.ALREADY_SCHEDULED, meeting=shown.data))


async def post_notice(
    ports: SchedulePorts, incident: Incident, conversation: ConversationReference, notice: MultilingualText
) -> bool:
    """Post ``notice`` when the conversation is writable; whether it was posted (a failure is logged, never raised)."""
    writable = await conversation_is_writable(ports.conversations, conversation)
    if not writable.is_success or not writable.data:
        logger.info("postmortem_notice_skipped", incident_id=incident.id, error_code=writable.error_code)
        return False
    posted = await ports.conversations.post(conversation, notice)
    if not posted.is_success:
        logger.warning("postmortem_notice_failed", incident_id=incident.id, error_code=posted.error_code)
    return posted.is_success


def as_failure[T](result: OperationResult[Any]) -> OperationResult[T]:
    """``result``'s failure as an error result of another type: status, message, code and retry delay kept."""
    return OperationResult.error(
        status=result.status, message=result.message or "", error_code=result.error_code, retry_after=result.retry_after
    )
