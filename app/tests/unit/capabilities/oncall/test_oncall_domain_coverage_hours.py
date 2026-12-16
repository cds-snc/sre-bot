"""Unit tests for coverage hours and member zones in the on-call domain.

Pure functions over frozen values, so there is nothing to stub. Every expected instant is built
from ``ZoneInfo`` at run time (a member's 09:00 in their own zone), never from a pinned UTC offset,
so a tzdata release that changes a province's rules changes the expectation with it. America/Regina
keeps UTC-6 all year and Toronto observes daylight saving, so a pair of them shows a change of the
hour between the two zones across a daylight saving date.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from capabilities.oncall.domain import (
    Coverage,
    OnCallPerson,
    Rotation,
    coverage_resumes,
    coverage_window,
    member_zone,
    on_duty,
    shift_windows,
    whos_on,
)

pytestmark = pytest.mark.unit

TORONTO = ZoneInfo("America/Toronto")
REGINA = ZoneInfo("America/Regina")
HALIFAX = ZoneInfo("America/Halifax")
YELLOWKNIFE = ZoneInfo("America/Yellowknife")
WEEKDAYS = Coverage(weekdays=frozenset({1, 2, 3, 4, 5}), start=time(9), end=time(17))
ALICE = OnCallPerson(email="alice@example.org", account=None)
BOB = OnCallPerson(email="bob@example.org", account=None)
CAROL = OnCallPerson(email="carol@example.org", account=None)
# Monday 2027-01-04, a week in winter; the rotation hands over at 09:00 Toronto time.
START = datetime(2027, 1, 4, 9, tzinfo=TORONTO)


def _rotation(
    *,
    members: tuple[OnCallPerson, ...] = (ALICE, BOB),
    zones: tuple[tuple[OnCallPerson, ZoneInfo], ...] = (),
    coverage: Coverage | None = WEEKDAYS,
    weeks_per_shift: int = 1,
    start: datetime = START,
) -> Rotation:
    return Rotation(
        name="r", members=members, weeks_per_shift=weeks_per_shift, start=start, coverage=coverage, member_zones=zones
    )


def _local(day: date, hour: int, zone: ZoneInfo, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)


MONDAY = date(2027, 1, 4)
FRIDAY = date(2027, 1, 8)


def test_coverage_refuses_an_end_before_its_start() -> None:
    with pytest.raises(ValueError, match="start before"):
        Coverage(weekdays=frozenset({1}), start=time(17), end=time(9))


def test_coverage_refuses_no_weekday_and_a_weekday_outside_iso() -> None:
    with pytest.raises(ValueError, match="weekday"):
        Coverage(weekdays=frozenset(), start=time(9), end=time(17))
    with pytest.raises(ValueError, match="weekday"):
        Coverage(weekdays=frozenset({0}), start=time(9), end=time(17))


def test_a_member_without_a_zone_takes_the_rotations() -> None:
    rotation = _rotation(zones=((BOB, REGINA),))

    assert member_zone(rotation, ALICE) == TORONTO
    assert member_zone(rotation, BOB) == REGINA


def test_inside_hours_the_weeks_member_is_on_duty() -> None:
    assert on_duty(_rotation(), _local(MONDAY, 10, TORONTO)) == ALICE


@pytest.mark.parametrize(
    "instant",
    [
        _local(FRIDAY, 17, TORONTO),
        _local(FRIDAY, 23, TORONTO),
        _local(date(2027, 1, 9), 12, TORONTO),
        _local(date(2027, 1, 5), 8, TORONTO, 59),
    ],
    ids=["friday-17:00-end-excluded", "friday-evening", "saturday", "tuesday-before-09:00"],
)
def test_outside_hours_nobody_is_on_duty(instant: datetime) -> None:
    assert on_duty(_rotation(), instant) is None


def test_without_coverage_the_weeks_member_is_on_duty_at_every_hour() -> None:
    rotation = _rotation(coverage=None)
    saturday_night = _local(date(2027, 1, 9), 23, TORONTO)

    assert on_duty(rotation, saturday_night) == whos_on(rotation, saturday_night) == ALICE


def test_a_member_is_covered_in_their_own_zone() -> None:
    rotation = _rotation(members=(BOB, ALICE), zones=((BOB, YELLOWKNIFE),))
    their_nine = _local(MONDAY, 9, YELLOWKNIFE)

    assert on_duty(rotation, their_nine - timedelta(minutes=1)) is None
    assert on_duty(rotation, their_nine) == BOB
    assert on_duty(rotation, _local(FRIDAY, 17, YELLOWKNIFE) - timedelta(minutes=1)) == BOB
    assert on_duty(rotation, _local(FRIDAY, 17, YELLOWKNIFE)) is None


def test_two_week_shifts_cover_each_weekday_of_both_weeks() -> None:
    rotation = _rotation(weeks_per_shift=2)

    assert on_duty(rotation, _local(date(2027, 1, 14), 12, TORONTO)) == ALICE
    assert on_duty(rotation, _local(date(2027, 1, 16), 12, TORONTO)) is None
    assert on_duty(rotation, _local(date(2027, 1, 18), 12, TORONTO)) == BOB


def test_a_member_east_of_the_rotation_is_not_covered_before_the_handover() -> None:
    # Monday 09:00 in Halifax is before the 09:00 Toronto handover: that hour is the previous
    # member's shift, outside their own hours, so nobody is on duty until the handover.
    rotation = _rotation(members=(ALICE, BOB), zones=((BOB, HALIFAX),))
    halifax_nine = _local(date(2027, 1, 11), 9, HALIFAX)
    handover = _local(date(2027, 1, 11), 9, TORONTO)

    assert halifax_nine < handover
    assert on_duty(rotation, halifax_nine) is None
    assert on_duty(rotation, handover) == BOB
    assert coverage_resumes(rotation, halifax_nine) == handover


def test_coverage_resumes_is_none_while_covered_and_without_coverage() -> None:
    assert coverage_resumes(_rotation(), _local(MONDAY, 10, TORONTO)) is None
    assert coverage_resumes(_rotation(coverage=None), _local(date(2027, 1, 9), 12, TORONTO)) is None


def test_coverage_resumes_the_next_weekday_morning() -> None:
    assert coverage_resumes(_rotation(), _local(date(2027, 1, 5), 18, TORONTO)) == _local(date(2027, 1, 6), 9, TORONTO)


def test_coverage_resumes_across_the_weekend_in_the_next_members_zone() -> None:
    # Friday 18:00 in the Yellowknife member's zone; Monday is the next member's week, in Toronto.
    rotation = _rotation(members=(BOB, ALICE), zones=((BOB, YELLOWKNIFE),))

    resumes = coverage_resumes(rotation, _local(FRIDAY, 18, YELLOWKNIFE))

    assert resumes == _local(date(2027, 1, 11), 9, TORONTO)
    assert on_duty(rotation, resumes) == ALICE


def test_coverage_resumes_at_a_western_members_nine_after_the_handover() -> None:
    # The week passes to the Yellowknife member at 09:00 Toronto time; their own 09:00 comes later.
    rotation = _rotation(members=(ALICE, BOB), zones=((BOB, YELLOWKNIFE),))

    resumes = coverage_resumes(rotation, _local(FRIDAY, 18, TORONTO))

    assert resumes == _local(date(2027, 1, 11), 9, YELLOWKNIFE)
    assert on_duty(rotation, resumes) == BOB


def test_hours_follow_each_zones_own_rules_across_a_daylight_saving_change() -> None:
    # Toronto moves its clocks on 2027-03-14 and Regina does not: the member's 09:00 is a
    # different Toronto hour on either side, and stays 09:00 in their own zone.
    rotation = _rotation(members=(BOB,), zones=((BOB, REGINA),), start=datetime(2027, 3, 1, 9, tzinfo=TORONTO))
    before, after = _local(date(2027, 3, 12), 9, REGINA), _local(date(2027, 3, 15), 9, REGINA)

    assert on_duty(rotation, before) == on_duty(rotation, after) == BOB
    assert on_duty(rotation, before - timedelta(minutes=1)) is None
    assert on_duty(rotation, after - timedelta(minutes=1)) is None
    assert before.astimezone(TORONTO).hour != after.astimezone(TORONTO).hour
    assert coverage_resumes(rotation, _local(date(2027, 3, 12), 18, REGINA)) == after


def test_coverage_window_is_the_shifts_first_covered_day_in_the_members_zone() -> None:
    rotation = _rotation(members=(BOB, ALICE), zones=((BOB, YELLOWKNIFE),))
    shift = shift_windows(rotation, _local(MONDAY, 10, TORONTO), 0)[0]

    assert coverage_window(rotation, shift) == (_local(MONDAY, 9, YELLOWKNIFE), _local(MONDAY, 17, YELLOWKNIFE))


def test_coverage_window_skips_a_day_that_starts_before_the_shift() -> None:
    # The Halifax member's Monday 09:00 is before the handover, so their first full window is Tuesday.
    rotation = _rotation(members=(BOB, ALICE), zones=((BOB, HALIFAX),))
    shift = shift_windows(rotation, _local(MONDAY, 10, TORONTO), 0)[0]

    assert coverage_window(rotation, shift) == (_local(date(2027, 1, 5), 9, HALIFAX), _local(date(2027, 1, 5), 17, HALIFAX))


def test_coverage_window_is_none_without_coverage() -> None:
    rotation = _rotation(coverage=None)

    assert coverage_window(rotation, shift_windows(rotation, START, 0)[0]) is None


def test_a_rotation_in_utc_still_answers_coverage() -> None:
    rotation = _rotation(start=datetime(2027, 1, 4, 14, tzinfo=UTC))

    assert member_zone(rotation, ALICE) == UTC
    assert on_duty(rotation, datetime(2027, 1, 4, 14, tzinfo=UTC)) == ALICE
    assert on_duty(rotation, datetime(2027, 1, 4, 17, tzinfo=UTC)) is None
