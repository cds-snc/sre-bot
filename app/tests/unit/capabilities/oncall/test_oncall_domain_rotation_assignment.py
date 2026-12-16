"""Unit tests for the weekly rotation assignment logic of the on-call domain.

Pure functions over frozen values, so there is nothing to stub. Assertions are on the member
chosen and the shift windows produced at fixed instants, never on the wall clock. The local-time
cases use a rotation starting in America/Toronto and instants given in UTC, as the source's clock
gives them, so a handover that drifts with daylight saving shows as the wrong member.
"""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from capabilities.oncall.domain import OnCallPerson, Rotation, shift_windows, whos_on

pytestmark = pytest.mark.unit

START = datetime(2026, 1, 5, 9, tzinfo=UTC)


def _rotation(members: int = 3, weeks_per_shift: int = 1) -> Rotation:
    people = tuple(OnCallPerson(email=f"m{index}@example.org", account=None) for index in range(members))
    return Rotation(name="r", members=people, weeks_per_shift=weeks_per_shift, start=START)


def _email(person: OnCallPerson) -> str | None:
    return person.email


def test_first_member_is_on_call_at_the_start() -> None:
    assert _email(whos_on(_rotation(), START)) == "m0@example.org"


def test_second_member_takes_over_after_one_week() -> None:
    assert _email(whos_on(_rotation(), START + timedelta(weeks=1, hours=1))) == "m1@example.org"


def test_member_changes_exactly_at_the_shift_boundary() -> None:
    boundary = START + timedelta(weeks=1)

    assert _email(whos_on(_rotation(), boundary - timedelta(seconds=1))) == "m0@example.org"
    assert _email(whos_on(_rotation(), boundary)) == "m1@example.org"


def test_shift_of_two_weeks_keeps_the_member_for_both_weeks() -> None:
    rotation = _rotation(weeks_per_shift=2)

    assert _email(whos_on(rotation, START + timedelta(weeks=1, days=6))) == "m0@example.org"
    assert _email(whos_on(rotation, START + timedelta(weeks=2))) == "m1@example.org"


def test_order_wraps_around_after_the_last_member() -> None:
    assert _email(whos_on(_rotation(members=3), START + timedelta(weeks=3))) == "m0@example.org"


def test_single_member_is_always_on_call() -> None:
    rotation = _rotation(members=1)

    assert _email(whos_on(rotation, START + timedelta(weeks=17))) == "m0@example.org"


def test_a_start_in_the_future_counts_back_from_the_start_with_wrap_around() -> None:
    assert _email(whos_on(_rotation(members=3), START - timedelta(days=1))) == "m2@example.org"


def test_shift_windows_begin_with_the_active_shift_and_stop_at_the_horizon() -> None:
    at = START + timedelta(weeks=1, days=2)

    shifts = shift_windows(_rotation(), at, horizon_weeks=2)

    assert [(_email(shift.person), shift.start) for shift in shifts] == [
        ("m1@example.org", START + timedelta(weeks=1)),
        ("m2@example.org", START + timedelta(weeks=2)),
        ("m0@example.org", START + timedelta(weeks=3)),
    ]
    assert shifts[0].end == START + timedelta(weeks=2)


TORONTO = ZoneInfo("America/Toronto")
LOCAL_START = datetime(2026, 9, 7, 9, tzinfo=TORONTO)


def _local_rotation(start: datetime = LOCAL_START, members: int = 4) -> Rotation:
    people = tuple(OnCallPerson(email=f"m{index}@example.org", account=None) for index in range(members))
    return Rotation(name="r", members=people, weeks_per_shift=1, start=start)


def _member_of_week(monday: date) -> str:
    return f"m{((monday - LOCAL_START.date()).days // 7) % 4}@example.org"


@pytest.mark.parametrize(
    "monday",
    [
        date(2027, 1, 11),  # winter
        date(2027, 6, 7),  # summer
        date(2026, 10, 26),  # starts the week containing fall-back (2026-11-01)
        date(2026, 11, 2),  # ends it
        date(2027, 3, 8),  # starts the week containing spring-forward (2027-03-14)
        date(2027, 3, 15),  # ends it
        date(2027, 11, 1),  # starts the week containing fall-back (2027-11-07)
        date(2027, 11, 8),  # ends it
    ],
)
@pytest.mark.parametrize("minute_offset", [-1, 0, 1])
def test_handover_is_at_the_local_start_time_whatever_the_utc_offset(monday: date, minute_offset: int) -> None:
    rotation = _local_rotation()
    local = datetime(monday.year, monday.month, monday.day, 9, tzinfo=TORONTO) + timedelta(minutes=minute_offset)
    at = local.astimezone(UTC)
    expected = _member_of_week(monday - timedelta(weeks=1) if minute_offset < 0 else monday)

    active = shift_windows(rotation, at, horizon_weeks=0)[0]

    assert _email(whos_on(rotation, at)) == expected
    assert _email(active.person) == expected
    assert active.start <= at < active.end


@pytest.mark.parametrize(
    "start",
    [
        LOCAL_START,
        datetime(2026, 9, 6, 2, 30, tzinfo=TORONTO),  # Sunday 02:30, absent on spring-forward day
        datetime(2026, 9, 6, 1, 30, tzinfo=TORONTO),  # Sunday 01:30, repeated on fall-back day
    ],
)
def test_whos_on_always_names_the_member_of_the_window_containing_the_instant(start: datetime) -> None:
    rotation = _local_rotation(start)
    at = datetime(2026, 9, 1, tzinfo=UTC)
    while at < datetime(2027, 12, 1, tzinfo=UTC):
        active = shift_windows(rotation, at, horizon_weeks=0)[0]

        assert active.start <= at < active.end, at
        assert whos_on(rotation, at) == active.person, at
        at += timedelta(minutes=30)


def test_consecutive_windows_meet_and_each_starts_at_the_local_start_time() -> None:
    at = datetime(2026, 10, 20, tzinfo=UTC)

    shifts = shift_windows(_local_rotation(), at, horizon_weeks=26)

    assert all(earlier.end == later.start for earlier, later in zip(shifts, shifts[1:], strict=False))
    assert {(shift.start.astimezone(TORONTO).weekday(), shift.start.astimezone(TORONTO).hour) for shift in shifts} == {(0, 9)}


def test_the_view_starts_with_this_weeks_shift_half_an_hour_after_a_summer_handover() -> None:
    at = datetime(2027, 6, 7, 9, 30, tzinfo=TORONTO).astimezone(UTC)

    shifts = shift_windows(_local_rotation(), at, horizon_weeks=1)

    assert shifts[0].start == datetime(2027, 6, 7, 9, tzinfo=TORONTO)
    assert _email(shifts[0].person) == _member_of_week(date(2027, 6, 7))


def test_an_instant_given_in_the_rotations_own_zone_is_placed_by_its_absolute_time() -> None:
    rotation = _local_rotation(datetime(2026, 9, 6, 1, 30, tzinfo=TORONTO))
    # 01:15 EST on fall-back day comes after the 01:30 EDT handover, though its wall clock is earlier.
    at = datetime(2026, 11, 1, 1, 15, fold=1, tzinfo=TORONTO)

    assert whos_on(rotation, at) == whos_on(rotation, at.astimezone(UTC))
    assert shift_windows(rotation, at, horizon_weeks=0)[0].start == datetime(2026, 11, 1, 1, 30, tzinfo=TORONTO)
