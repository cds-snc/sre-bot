"""On-call domain types and the weekly rotation assignment logic.

Frozen dataclasses only: the vocabulary of ``api.py``, free of any vendor, platform or
feature. ``whos_on`` and ``shift_windows`` implement the self-managed weekly rotation: the
member at ``start`` takes the first shift, each shift lasts ``weeks_per_shift`` weeks and
the order wraps around. Shifts are counted on the local clock of ``start``'s zone, so the
handover stays at the start's local time across daylight saving changes; an instant in any
zone is compared by its absolute time.

Coverage hours narrow a shift to working hours: the member on shift is on duty (``on_duty``)
only on the coverage weekdays, between its start and end, read in the member's own zone
(``member_zone``). ``coverage_resumes`` names the next instant someone is on duty again, and
``coverage_window`` a shift's first covered day, for display. Every offset comes from the
zone's rules (``ZoneInfo``), never from a fixed difference between two zones.

Overrides replace, never shift (decisions/oncall.md): an ``Override`` names who holds one shift,
named by the shift's local start date, as handovers inside it; nobody else's turn moves. ``assignee`` and ``apply_overrides`` read them; an override naming
someone no longer on the roster is not applied and its shift is flagged ``needs_attention``.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from enum import StrEnum
from zoneinfo import ZoneInfo

from capabilities.people.api import Account

OPSGENIE = "opsgenie"
ROTATIONS = "rotations"
# Every system a ``ScheduleReference`` may name: one per schedule source the lookup is built over.
SCHEDULE_SYSTEMS = frozenset({OPSGENIE, ROTATIONS})
SLACK_PLATFORM = "slack"
# Swap any shift and record anyone's time off (decisions/authorization.md); members act on their own without it.
MANAGE_PERMISSION = "oncall.rotation.manage"


class SchedulePurpose(StrEnum):
    """What a schedule is for (decisions/oncall.md): consumers invite people as on-call from ``on_call`` only.

    The schedule's source answers it; a reference never carries it, so whoever holds a reference
    cannot make a point-of-contact schedule look like on-call.
    """

    ON_CALL = "on_call"
    POINT_OF_CONTACT = "point_of_contact"


@dataclass(frozen=True)
class ScheduleReference:
    """A schedule in one source system: ``system`` selects the source, ``id`` is the source's key."""

    system: str
    id: str


@dataclass(frozen=True)
class OnCallPerson:
    """A person on call, by email, by platform account, or both."""

    email: str | None
    account: Account | None

    def __post_init__(self) -> None:
        if self.email is None and self.account is None:
            raise ValueError("an on-call person needs an email or an account")


@dataclass(frozen=True)
class Shift:
    """One person on call from ``start`` (inclusive) to ``end`` (exclusive).

    ``swapped_from`` names the scheduled member an override replaced; ``needs_attention`` marks a
    shift whose override names someone no longer on the roster, so the override was not applied.
    """

    person: OnCallPerson
    start: datetime
    end: datetime
    swapped_from: OnCallPerson | None = None
    needs_attention: bool = False


@dataclass(frozen=True)
class Handover:
    """From ``at`` (``None``: the shift's start) to the next handover or the shift's end, ``person`` holds the shift."""

    at: datetime | None
    person: OnCallPerson


@dataclass(frozen=True)
class Override:
    """Who holds the shift starting on local date ``shift``, as handovers in time order.

    A future shift is swapped whole (one handover at ``None``). On the shift in progress a swap adds a
    handover at the time it is made and keeps the earlier ones, so the part already worked, a swap
    back to the scheduled member included, keeps who held it.
    """

    shift: date
    handovers: tuple[Handover, ...]


@dataclass(frozen=True)
class Coverage:
    """The hours a rotation covers: ISO ``weekdays`` (1 Monday to 7 Sunday), from ``start`` (included) to ``end`` (excluded).

    The times are local, read in each member's own zone. A window across midnight is refused.
    """

    weekdays: frozenset[int]
    start: time
    end: time

    def __post_init__(self) -> None:
        if not self.weekdays or not self.weekdays <= frozenset(range(1, 8)):
            raise ValueError("coverage needs at least one weekday, each an ISO weekday from 1 to 7")
        if self.start.tzinfo is not None or self.end.tzinfo is not None:
            raise ValueError("coverage times are local; remove the UTC offset")
        if self.start >= self.end:
            raise ValueError("coverage needs its start before its end")


@dataclass(frozen=True)
class Rotation:
    """A weekly rotation: ``members`` take turns for ``weeks_per_shift`` weeks from ``start``.

    ``start``'s zone is the rotation's: every shift starts at ``start``'s local time. A local
    start that does not exist on a given day takes the offset before the gap, and one that
    occurs twice takes its first occurrence (``fold`` 0, as RFC 5545 reads a local time).
    ``coverage`` ``None`` covers every hour of a shift; ``member_zones`` names the zone of each
    member whose zone is not the rotation's.
    """

    name: str
    members: tuple[OnCallPerson, ...]
    weeks_per_shift: int
    start: datetime
    coverage: Coverage | None = None
    member_zones: tuple[tuple[OnCallPerson, ZoneInfo], ...] = ()


@dataclass(frozen=True)
class HandoverPost:
    """Where a rotation announces each handover: a conversation of the configured Slack workspace, by its id."""

    channel_id: str
    enabled: bool = True


@dataclass(frozen=True)
class Schedule:
    """A schedule with its purpose, its rotations and the shifts from the active one through the horizon."""

    reference: ScheduleReference
    name: str
    rotations: tuple[Rotation, ...]
    shifts: tuple[Shift, ...]
    purpose: SchedulePurpose


def whos_on(rotation: Rotation, at: datetime) -> OnCallPerson:
    """Return the member on call at ``at``; a time before ``start`` counts back from it, wrapping."""
    return _member(rotation, _shift_index(rotation, at))


def shift_windows(rotation: Rotation, at: datetime, horizon_weeks: int) -> tuple[Shift, ...]:
    """Return the shift active at ``at`` and every shift starting before ``at`` plus ``horizon_weeks``."""
    index = _shift_index(rotation, at)
    end = at.astimezone(UTC) + timedelta(weeks=horizon_weeks)
    shifts: list[Shift] = []
    while (start := _shift_start(rotation, index)).astimezone(UTC) < end or not shifts:
        shifts.append(Shift(person=_member(rotation, index), start=start, end=_shift_start(rotation, index + 1)))
        index += 1
    return tuple(shifts)


def shift_at(rotation: Rotation, at: datetime) -> Shift:
    """Return the computed shift containing ``at``."""
    index = _shift_index(rotation, at)
    return Shift(person=_member(rotation, index), start=_shift_start(rotation, index), end=_shift_start(rotation, index + 1))


def shift_on(rotation: Rotation, day: date) -> Shift | None:
    """Return the computed shift starting on local date ``day`` in the rotation's zone, or ``None`` when none starts then."""
    shift = shift_at(rotation, datetime.combine(day, rotation.start.time(), tzinfo=rotation.start.tzinfo))
    return shift if shift_day(rotation, shift) == day else None


def shift_day(rotation: Rotation, shift: Shift) -> date:
    """Return the local date a shift starts on, the key its override is stored under."""
    return shift.start.astimezone(rotation.start.tzinfo).date()


def assignee(rotation: Rotation, at: datetime, overrides: Mapping[date, Override] | None = None) -> OnCallPerson:
    """Return who holds the shift at ``at``: the override's handover then in force, else the scheduled member."""
    shift = shift_at(rotation, at)
    instant = at.astimezone(UTC)
    for part in _parts(rotation, shift, (overrides or {}).get(shift_day(rotation, shift))):
        if part.start.astimezone(UTC) <= instant < part.end.astimezone(UTC):
            return part.person
    return shift.person


def apply_overrides(rotation: Rotation, shifts: tuple[Shift, ...], overrides: Mapping[date, Override]) -> tuple[Shift, ...]:
    """Return ``shifts`` with each override applied to its own shift only, split at each handover inside it."""
    return tuple(part for shift in shifts for part in _parts(rotation, shift, overrides.get(shift_day(rotation, shift))))


def _parts(rotation: Rotation, shift: Shift, override: Override | None) -> tuple[Shift, ...]:
    """The shift cut at its override's handovers; a handover to someone off the roster keeps the scheduled member, flagged."""
    if override is None:
        return (shift,)
    points: list[tuple[datetime, OnCallPerson, bool]] = [(shift.start, shift.person, False)]
    for handover in override.handovers:
        at = shift.start if handover.at is None else max(handover.at, shift.start, key=lambda instant: instant.astimezone(UTC))
        if at.astimezone(UTC) >= shift.end.astimezone(UTC):
            continue
        rostered = handover.person in rotation.members
        point = (at, handover.person if rostered else shift.person, not rostered)
        if points[-1][0].astimezone(UTC) == at.astimezone(UTC):
            points[-1] = point
        else:
            points.append(point)
    parts: list[Shift] = []
    for index, (start, person, flagged) in enumerate(points):
        end = points[index + 1][0] if index + 1 < len(points) else shift.end
        swapped_from = shift.person if person != shift.person else None
        if parts and (parts[-1].person, parts[-1].needs_attention) == (person, flagged):
            parts[-1] = replace(parts[-1], end=end)
        else:
            parts.append(Shift(person=person, start=start, end=end, swapped_from=swapped_from, needs_attention=flagged))
    return tuple(parts)


def member_zone(rotation: Rotation, person: OnCallPerson) -> tzinfo:
    """Return the member's own zone, or the rotation's when the member names none."""
    for member, zone in rotation.member_zones:
        if member == person:
            return zone
    rotation_zone = rotation.start.tzinfo
    if rotation_zone is None:
        raise ValueError("a rotation's start must be timezone-aware")
    return rotation_zone


def on_duty(rotation: Rotation, at: datetime, overrides: Mapping[date, Override] | None = None) -> OnCallPerson | None:
    """Return who holds the shift at ``at`` (overrides applied) when ``at`` is inside their coverage hours, else ``None``."""
    person = assignee(rotation, at, overrides)
    coverage = rotation.coverage
    if coverage is None:
        return person
    local = at.astimezone(member_zone(rotation, person))
    if local.isoweekday() in coverage.weekdays and coverage.start <= local.time() < coverage.end:
        return person
    return None


def coverage_resumes(rotation: Rotation, at: datetime, overrides: Mapping[date, Override] | None = None) -> datetime | None:
    """Return the next instant after ``at`` someone is on duty, or ``None`` while covered or without coverage.

    Coverage starts again either at a member's local start time or at a handover, so those are the
    candidates; the search spans one full cycle of the rotation and a week more.
    """
    coverage = rotation.coverage
    if coverage is None or on_duty(rotation, at, overrides) is not None:
        return None
    instant = at.astimezone(UTC)
    days = 7 * rotation.weeks_per_shift * len(rotation.members) + 8
    candidates: set[datetime] = set()
    for zone in _zones(rotation):
        first = instant.astimezone(zone).date()
        candidates.update(_local_at(first + timedelta(days=offset), coverage.start, zone) for offset in range(days))
    index = _shift_index(rotation, at)
    candidates.update(_shift_start(rotation, index + step) for step in range(1, len(rotation.members) + 2))
    covered = sorted(c for c in candidates if c.astimezone(UTC) > instant and on_duty(rotation, c, overrides) is not None)
    return covered[0] if covered else None


def coverage_window(rotation: Rotation, shift: Shift) -> tuple[datetime, datetime] | None:
    """Return the shift's first covered day as its local start and end in the member's zone, or ``None`` without coverage.

    A day whose start falls before the shift's handover is skipped, so the window is a whole day of the shift.
    """
    coverage = rotation.coverage
    if coverage is None:
        return None
    zone = member_zone(rotation, shift.person)
    day = shift.start.astimezone(zone).date()
    while (start := _local_at(day, coverage.start, zone)) < shift.end:
        if day.isoweekday() in coverage.weekdays and start >= shift.start:
            return start, _local_at(day, coverage.end, zone)
        day += timedelta(days=1)
    return None


def _zones(rotation: Rotation) -> tuple[tzinfo, ...]:
    return tuple(dict.fromkeys(member_zone(rotation, member) for member in rotation.members))


def _local_at(day: date, at: time, zone: tzinfo) -> datetime:
    return datetime.combine(day, at, tzinfo=zone)


def _member(rotation: Rotation, index: int) -> OnCallPerson:
    return rotation.members[index % len(rotation.members)]


def _shift_start(rotation: Rotation, index: int) -> datetime:
    """The start of shift ``index``: ``start`` plus whole shifts on the local clock (same-zone arithmetic)."""
    return rotation.start + index * timedelta(weeks=rotation.weeks_per_shift)


def _shift_index(rotation: Rotation, at: datetime) -> int:
    """The index of the shift containing ``at``: its start is at or before ``at`` and the next one after.

    The index is first counted on the local clock, then checked against the shift starts as UTC
    instants, since two datetimes sharing a zone compare by wall clock and ignore ``fold``.
    """
    instant = at.astimezone(UTC)
    local_at = at.astimezone(rotation.start.tzinfo).replace(tzinfo=None)
    index = (local_at - rotation.start.replace(tzinfo=None)) // timedelta(weeks=rotation.weeks_per_shift)
    if _shift_start(rotation, index).astimezone(UTC) > instant:
        return index - 1
    if _shift_start(rotation, index + 1).astimezone(UTC) <= instant:
        return index + 1
    return index
