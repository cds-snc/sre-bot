"""The booked postmortem meeting: its state, derived from the calendar, its reschedule and its cancel.

``meeting_state`` reads the meeting the incident's reference names. With no
reference it is none, without a calendar call. A meeting the calendar no longer
holds is missing. One whose end has passed is ended, and any other (one in
progress included) is upcoming. The state is never stored: the calendar owns the
meeting (decisions/incident-management.md, Postmortem).

``reschedule`` moves an upcoming meeting, the same event, to another time:
1. It finds the conversation's incident, then checks that the person holds one of
   the allowed roles, or declared the incident when none of them is held
   (``check_incident_role``). This happens before any calendar call.
2. It reads the meeting again. An ended or missing meeting is an outcome and is
   never patched.
3. A time the person picked is taken as given (no calendar, window or holiday check)
   when it is in the future.
4. Otherwise the search runs as a schedule's does, from the number of days given,
   without the meeting's current time:
   - Unless the person replaced the invitees, every current role holder must attend
     and the event's other invitees are invited. A role holder the event does not
     invite is named, never added.
5. The patch sends the new time, and the invitees only when they were replaced (the
   calendar replaces the whole list). A failed patch writes nothing else.
6. The channel notice is then posted when the conversation is writable, and one
   rescheduled event is sent. The incident record is not written: the meeting keeps
   its id.

``cancel`` deletes the upcoming meeting the person confirmed, after the same role check:
1. It reads the record and the meeting again. When the record names another meeting, or
   the meeting has ended or is gone, that is an outcome and nothing is deleted.
2. It deletes the meeting at the version read (the commit point; the calendar tells the
   invitees). A meeting changed in between, moved to the past for example, stays and is an
   outcome. A failed deletion changes nothing. Only a booking that finds the meeting ended
   or gone replaces the reference, so no other meeting takes its place while it is upcoming.
3. It removes the incident's reference by compare-and-set on that meeting's id, so a
   meeting booked once this one was gone keeps its reference. A failed removal is logged
   and never undoes the cancel: a reference still naming the deleted meeting is replaced
   by the next schedule.
4. It posts the channel notice when the conversation is writable and sends one
   cancelled event.

``prepare_reschedule`` fills the reschedule view after the same role check: the
pickers default as the schedule view's do, and the event's invitees that none of the
picked people's addresses account for are named, since replacing the invitees removes
them (a person known only by an address cannot be put in a picker).
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import structlog

from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.api import (
    ConversationReference,
    Incident,
    MeetingChange,
    MeetingScheduler,
    ReferenceKind,
    ScheduledMeeting,
    check_incident_role,
    find_incident_for_conversation,
)
from features.incident.postmortem.domain import (
    Attendee,
    HolidayLookupFailure,
    NoSlotReason,
    Slot,
    SlotPolicy,
    SlotSearch,
    candidate_slots,
    find_slot,
    search_start_date,
)
from features.incident.postmortem.interfaces import MeetingCancelledEvent, MeetingRescheduledEvent, ScheduleTexts
from features.incident.postmortem.service.schedule import (
    SchedulePorts,
    as_failure,
    default_pickers,
    has_ended,
    post_notice,
    read_attendees,
    read_busy,
    read_holidays,
    role_holders,
)

logger = structlog.get_logger()


class MeetingState(StrEnum):
    """Where the incident's booked meeting stands on the calendar."""

    NONE = "none"
    UPCOMING = "upcoming"
    ENDED = "ended"
    MISSING = "missing"


@dataclass(frozen=True)
class MeetingView:
    """The meeting's state and, when the calendar holds it, the meeting as it stands."""

    state: MeetingState
    meeting: ScheduledMeeting | None = None


@dataclass(frozen=True)
class Invitees:
    """A replacement invitee list: the accounts who must attend and those invited."""

    required: tuple[str, ...]
    optional: tuple[str, ...]


@dataclass(frozen=True)
class RescheduleRequest:
    """A reschedule's submission.

    Attributes:
        user_id: Platform account of the person asking.
        start_after_days: Days after today the search starts.
        now: The submission time.
        picked_start: A time the person picked, taken without a calendar check.
        replace: A new invitee list; ``None`` keeps the event's invitees.
        seen_version: The meeting version the person was shown; ``None`` acts on the version read at submission.
    """

    user_id: str
    start_after_days: int
    now: datetime
    picked_start: datetime | None = None
    replace: Invitees | None = None
    seen_version: str | None = None


class RescheduleState(StrEnum):
    """What a reschedule did."""

    RESCHEDULED = "rescheduled"
    NO_SLOT = "no_slot"
    ENDED = "ended"
    MISSING = "missing"
    PAST_TIME = "past_time"
    CHANGED = "changed"


@dataclass(frozen=True)
class RescheduleOutcome:
    """A reschedule's outcome.

    Attributes:
        state: What the reschedule did.
        meeting: The meeting as moved, or the ended meeting as it stands.
        previous_start: Where a moved meeting started before.
        search: The slot search with the people to name; ``None`` for a picked time.
        reason: Why no slot qualified, with ``NO_SLOT``.
        picked: The time was the person's, not checked against any calendar.
        holidays_unavailable: The search ran without holidays because they could not be read.
        not_invited: Role holders the event does not invite, who must attend the search.
        notice_posted: Whether the channel notice was posted.
    """

    state: RescheduleState
    meeting: ScheduledMeeting | None = None
    previous_start: datetime | None = None
    search: SlotSearch | None = None
    reason: NoSlotReason | None = None
    picked: bool = False
    holidays_unavailable: bool = False
    not_invited: tuple[str, ...] = ()
    notice_posted: bool = False


@dataclass(frozen=True)
class ReschedulePrefill:
    """The reschedule view's defaults, or the state that leaves nothing to reschedule.

    Attributes:
        state: Where the meeting stands; only ``UPCOMING`` carries pickers.
        meeting: The meeting as the calendar holds it, when it does.
        required: Accounts who must attend by default.
        optional: Accounts invited by default.
        calendar_only: The event's invitee addresses no defaulted account has.
    """

    state: MeetingState
    meeting: ScheduledMeeting | None = None
    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    calendar_only: tuple[str, ...] = ()


@dataclass(frozen=True)
class CancelRequest:
    """A confirmed cancel: who asked, the meeting they were shown (and its version, when known), and when."""

    user_id: str
    meeting_id: str
    now: datetime
    seen_version: str | None = None


class CancelState(StrEnum):
    """What a cancel did."""

    CANCELLED = "cancelled"
    ENDED = "ended"
    MISSING = "missing"
    CHANGED = "changed"


@dataclass(frozen=True)
class CancelOutcome:
    """A cancel's outcome.

    Attributes:
        state: What the cancel did; ``CHANGED`` when the record names another meeting than the one
            confirmed, or the meeting changed in the calendar after it was read.
        meeting: The meeting as it stood when cancelled, with ``CANCELLED``.
        notice_posted: Whether the channel notice was posted.
    """

    state: CancelState
    meeting: ScheduledMeeting | None = None
    notice_posted: bool = False


async def prepare_reschedule(
    ports: SchedulePorts,
    conversation: ConversationReference,
    *,
    user_id: str,
    roles: Collection[IncidentRole],
    now: datetime,
) -> OperationResult[ReschedulePrefill]:
    """Role-check ``user_id``, then default the reschedule view from the meeting as it stands.

    Returns:
        The prefill; the store's refusal, the role refusal (``INCIDENT_ROLE_REQUIRED``),
        or a failed calendar or directory read as their classified results.
    """
    found = await find_incident_for_conversation(ports.incidents, conversation)
    if not found.is_success or found.data is None:
        return as_failure(found)
    incident = found.data
    allowed = check_incident_role(incident, user_id, roles)
    if not allowed.is_success:
        return as_failure(allowed)
    view = await meeting_state(ports.scheduler, incident, now=now)
    if not view.is_success or view.data is None:
        return as_failure(view)
    if view.data.state is not MeetingState.UPCOMING or view.data.meeting is None:
        return OperationResult.success(ReschedulePrefill(view.data.state, view.data.meeting))
    meeting = view.data.meeting
    required, optional = await default_pickers(ports.conversations, conversation, incident, opener=user_id)
    emails = await ports.attendees.emails_for(conversation, tuple(dict.fromkeys(required + optional)))
    if not emails.is_success or emails.data is None:
        return as_failure(emails)
    known = {address.strip().casefold() for address in emails.data.values() if address}
    calendar_only = tuple(address for address in dict.fromkeys(meeting.attendees) if address.strip().casefold() not in known)
    return OperationResult.success(
        ReschedulePrefill(MeetingState.UPCOMING, meeting, required=required, optional=optional, calendar_only=calendar_only)
    )


async def current_meeting(
    ports: SchedulePorts, conversation: ConversationReference, *, now: datetime
) -> OperationResult[MeetingView]:
    """Find the conversation's incident and derive where its meeting stands; a refusal or failed read is returned classified."""
    found = await find_incident_for_conversation(ports.incidents, conversation)
    if not found.is_success or found.data is None:
        return as_failure(found)
    return await meeting_state(ports.scheduler, found.data, now=now)


async def meeting_state(scheduler: MeetingScheduler, incident: Incident, *, now: datetime) -> OperationResult[MeetingView]:
    """Derive where the incident's meeting stands; a failed calendar read is returned classified."""
    reference = incident.postmortem_meeting
    if reference is None:
        return OperationResult.success(MeetingView(MeetingState.NONE))
    read = await scheduler.get(reference.vendor_id)
    if read.status is OperationStatus.NOT_FOUND:
        return OperationResult.success(MeetingView(MeetingState.MISSING))
    if not read.is_success or read.data is None:
        return as_failure(read)
    state = MeetingState.ENDED if has_ended(read.data, now) else MeetingState.UPCOMING
    return OperationResult.success(MeetingView(state, read.data))


async def reschedule(
    ports: SchedulePorts,
    conversation: ConversationReference,
    request: RescheduleRequest,
    *,
    policy: SlotPolicy,
    holiday_failure: HolidayLookupFailure,
    texts: ScheduleTexts,
    roles: Collection[IncidentRole],
) -> OperationResult[RescheduleOutcome]:
    """Move the incident's upcoming meeting, or say why it was not moved.

    Args:
        ports: The ports read and written.
        conversation: The incident's conversation the view was opened from.
        request: The submission.
        policy: The search policy ([incident_postmortem] settings).
        holiday_failure: What a failed holiday read does.
        texts: The notice's wording.
        roles: The incident roles that may change the meeting ([incident_postmortem] meeting_change_roles).

    Returns:
        The outcome; ``CHANGED`` when the meeting changed after the person was shown it, or after
        it was read (another reschedule or a hand edit won), with nothing patched, posted or sent; the store's
        refusal, the role refusal (``INCIDENT_ROLE_REQUIRED``), a failed read or a failed
        patch as their classified results, with nothing written.
    """
    found = await find_incident_for_conversation(ports.incidents, conversation)
    if not found.is_success or found.data is None:
        return as_failure(found)
    incident = found.data
    allowed = check_incident_role(incident, request.user_id, roles)
    if not allowed.is_success:
        return as_failure(allowed)

    view = await meeting_state(ports.scheduler, incident, now=request.now)
    if not view.is_success or view.data is None:
        return as_failure(view)
    if view.data.state is MeetingState.ENDED:
        return OperationResult.success(RescheduleOutcome(state=RescheduleState.ENDED, meeting=view.data.meeting))
    if view.data.meeting is None:
        return OperationResult.success(RescheduleOutcome(state=RescheduleState.MISSING))
    meeting = view.data.meeting
    if request.seen_version is not None and request.seen_version != meeting.version:
        logger.info("postmortem_meeting_reschedule_conflict", incident_id=incident.id, meeting_id=meeting.id)
        return OperationResult.success(RescheduleOutcome(state=RescheduleState.CHANGED))

    picked = request.picked_start
    if picked is not None and picked <= request.now:
        return OperationResult.success(RescheduleOutcome(state=RescheduleState.PAST_TIME))

    invited = await _invited(ports, conversation, incident, meeting, request.replace)
    if isinstance(invited, OperationResult):
        return invited
    attendees, not_invited = invited

    search: SlotSearch | None = None
    holidays_unavailable = False
    if picked is not None:
        slot = Slot(start=picked, end=picked + policy.duration)
    else:
        first = search_start_date(policy, request.now, request.start_after_days)
        holidays = await read_holidays(ports, incident, policy, first)
        holidays_unavailable = holidays is None
        if holidays is None and holiday_failure is HolidayLookupFailure.REFUSE:
            return OperationResult.success(
                RescheduleOutcome(
                    state=RescheduleState.NO_SLOT,
                    reason=NoSlotReason.HOLIDAYS_UNAVAILABLE,
                    holidays_unavailable=True,
                    not_invited=not_invited,
                )
            )
        candidates = tuple(
            candidate
            for candidate in candidate_slots(policy, first, holidays or frozenset(), now=request.now)
            if candidate.start != meeting.start
        )
        busy = await read_busy(ports, attendees, candidates)
        if not busy.is_success or busy.data is None:
            return as_failure(busy)
        search = find_slot(policy, attendees, busy.data, candidates)
        if search.slot is None:
            return OperationResult.success(
                RescheduleOutcome(
                    state=RescheduleState.NO_SLOT,
                    search=search,
                    reason=search.reason,
                    holidays_unavailable=holidays_unavailable,
                    not_invited=not_invited,
                )
            )
        slot = search.slot

    replaced = (
        tuple(dict.fromkeys(attendee.email for attendee in attendees if attendee.email)) if request.replace is not None else None
    )
    change = MeetingChange(start=slot.start, end=slot.end, time_zone=policy.time_zone, attendees=replaced)
    patched = await ports.scheduler.patch(meeting.id, change, if_version=request.seen_version or meeting.version)
    if patched.status is OperationStatus.NOT_FOUND:
        return OperationResult.success(RescheduleOutcome(state=RescheduleState.MISSING))
    if patched.error_code == ErrorCode.WRITE_CONFLICT:
        logger.info("postmortem_meeting_reschedule_conflict", incident_id=incident.id, meeting_id=meeting.id)
        return OperationResult.success(RescheduleOutcome(state=RescheduleState.CHANGED))
    if not patched.is_success or patched.data is None:
        return as_failure(patched)
    moved = patched.data

    notice_posted = await post_notice(ports, incident, conversation, texts.rescheduled_notice(moved))
    await ports.events.send_meeting_rescheduled(
        MeetingRescheduledEvent(
            incident_id=incident.id,
            conversation_id=conversation.vendor_id,
            user_id=request.user_id,
            meeting_id=moved.id,
            previous_start=meeting.start,
            start=moved.start,
            at=request.now,
        )
    )
    logger.info("postmortem_meeting_rescheduled", incident_id=incident.id, meeting_id=moved.id, picked=picked is not None)
    return OperationResult.success(
        RescheduleOutcome(
            state=RescheduleState.RESCHEDULED,
            meeting=moved,
            previous_start=meeting.start,
            search=search,
            picked=picked is not None,
            holidays_unavailable=holidays_unavailable,
            not_invited=not_invited,
            notice_posted=notice_posted,
        )
    )


async def cancel(
    ports: SchedulePorts,
    conversation: ConversationReference,
    request: CancelRequest,
    *,
    texts: ScheduleTexts,
    roles: Collection[IncidentRole],
) -> OperationResult[CancelOutcome]:
    """Delete the incident's upcoming meeting and clear its reference, or say why it was not cancelled.

    Args:
        ports: The ports read and written.
        conversation: The incident's conversation the view was opened from.
        request: The confirmed cancel.
        texts: The notice's wording.
        roles: The incident roles that may change the meeting ([incident_postmortem] meeting_change_roles).

    Returns:
        The outcome; the store's refusal, the role refusal (``INCIDENT_ROLE_REQUIRED``), or a
        failed read or deletion as their classified results, with nothing written.
    """
    found = await find_incident_for_conversation(ports.incidents, conversation)
    if not found.is_success or found.data is None:
        return as_failure(found)
    incident = found.data
    allowed = check_incident_role(incident, request.user_id, roles)
    if not allowed.is_success:
        return as_failure(allowed)
    if incident.postmortem_meeting is not None and incident.postmortem_meeting.vendor_id != request.meeting_id:
        return OperationResult.success(CancelOutcome(CancelState.CHANGED))

    view = await meeting_state(ports.scheduler, incident, now=request.now)
    if not view.is_success or view.data is None:
        return as_failure(view)
    if view.data.state is MeetingState.ENDED:
        return OperationResult.success(CancelOutcome(CancelState.ENDED))
    if view.data.meeting is None:
        return OperationResult.success(CancelOutcome(CancelState.MISSING))
    meeting = view.data.meeting
    if request.seen_version is not None and request.seen_version != meeting.version:
        logger.info("postmortem_meeting_cancel_conflict", incident_id=incident.id, meeting_id=meeting.id)
        return OperationResult.success(CancelOutcome(CancelState.CHANGED))

    deleted = await ports.scheduler.delete(meeting.id, if_version=request.seen_version or meeting.version)
    if deleted.status is OperationStatus.NOT_FOUND:
        return OperationResult.success(CancelOutcome(CancelState.MISSING))
    if deleted.error_code == ErrorCode.WRITE_CONFLICT:
        logger.info("postmortem_meeting_cancel_conflict", incident_id=incident.id, meeting_id=meeting.id)
        return OperationResult.success(CancelOutcome(CancelState.CHANGED))
    if not deleted.is_success:
        return as_failure(deleted)
    removed = await ports.incidents.replace_reference(
        incident.id, ReferenceKind.POSTMORTEM_MEETING, None, expected_vendor_id=meeting.id
    )
    if not removed.is_success:
        logger.warning(
            "postmortem_meeting_reference_not_removed",
            incident_id=incident.id,
            meeting_id=meeting.id,
            error_code=removed.error_code,
        )

    notice_posted = await post_notice(ports, incident, conversation, texts.cancelled_notice(meeting))
    await ports.events.send_meeting_cancelled(
        MeetingCancelledEvent(
            incident_id=incident.id,
            conversation_id=conversation.vendor_id,
            user_id=request.user_id,
            meeting_id=meeting.id,
            at=request.now,
        )
    )
    logger.info("postmortem_meeting_cancelled", incident_id=incident.id, meeting_id=meeting.id)
    return OperationResult.success(CancelOutcome(CancelState.CANCELLED, meeting, notice_posted))


async def _invited(
    ports: SchedulePorts,
    conversation: ConversationReference,
    incident: Incident,
    meeting: ScheduledMeeting,
    replace: Invitees | None,
) -> tuple[tuple[Attendee, ...], tuple[str, ...]] | OperationResult[RescheduleOutcome]:
    """The search's attendees and the role holders the event does not invite, or the directory's failed read.

    A replaced list is used as given. Otherwise every current role holder must attend,
    and each other address on the event is invited, known only by that address.
    """
    if replace is not None:
        attendees = await read_attendees(ports, conversation, replace.required, replace.optional)
        if isinstance(attendees, OperationResult):
            return as_failure(attendees)
        return attendees, ()
    holders = role_holders(incident)
    emails = await ports.attendees.emails_for(conversation, holders) if holders else OperationResult.success({})
    if not emails.is_success or emails.data is None:
        return as_failure(emails)
    on_event = {address.strip().casefold() for address in meeting.attendees}
    required = tuple(Attendee(holder, emails.data.get(holder), True) for holder in holders)
    not_invited = tuple(
        attendee.account_id
        for attendee in required
        if attendee.account_id and (attendee.email is None or attendee.email.strip().casefold() not in on_event)
    )
    holder_addresses = {attendee.email.strip().casefold() for attendee in required if attendee.email}
    others = tuple(
        Attendee(None, address, False)
        for address in dict.fromkeys(meeting.attendees)
        if address.strip().casefold() not in holder_addresses
    )
    return required + others, not_invited
