"""On-call domain types and the weekly rotation assignment logic.

Frozen dataclasses only: the vocabulary of ``api.py``, free of any vendor, platform or
feature. ``whos_on`` and ``shift_windows`` implement the self-managed weekly rotation: the
member at ``start`` takes the first shift, each shift lasts ``weeks_per_shift`` weeks and
the order wraps around. Shifts are counted on the local clock of ``start``'s zone, so the
handover stays at the start's local time across daylight saving changes; an instant in any
zone is compared by its absolute time.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

OPSGENIE = "opsgenie"
ROTATIONS = "rotations"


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
class Account:
    """A person's account on one platform, in one tenant when the platform has tenants."""

    platform: str
    tenant: str | None
    account_id: str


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
    """One person on call from ``start`` (inclusive) to ``end`` (exclusive)."""

    person: OnCallPerson
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Rotation:
    """A weekly rotation: ``members`` take turns for ``weeks_per_shift`` weeks from ``start``.

    ``start``'s zone is the rotation's: every shift starts at ``start``'s local time. A local
    start that does not exist on a given day takes the offset before the gap, and one that
    occurs twice takes its first occurrence (``fold`` 0, as RFC 5545 reads a local time).
    """

    name: str
    members: tuple[OnCallPerson, ...]
    weeks_per_shift: int
    start: datetime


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
