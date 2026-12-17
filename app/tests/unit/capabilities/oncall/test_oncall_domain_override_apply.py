"""Unit tests for overrides in the on-call domain: a substitute replaces one shift, never shifts others.

Pure functions over frozen values, so there is nothing to stub. Instants come from ``ZoneInfo`` at
run time, so the November daylight saving change is read from tzdata, not pinned as an offset. Each
test names the shift by its local start date, as stored overrides are keyed.
"""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from capabilities.oncall.domain import (
    Handover,
    OnCallPerson,
    Override,
    Rotation,
    apply_overrides,
    assignee,
    coverage_resumes,
    on_duty,
    shift_at,
    shift_on,
    shift_windows,
)

pytestmark = pytest.mark.unit

TORONTO = ZoneInfo("America/Toronto")
ALICE = OnCallPerson(email="alice@example.org", account=None)
BOB = OnCallPerson(email="bob@example.org", account=None)
CAROL = OnCallPerson(email="carol@example.org", account=None)
GONE = OnCallPerson(email="gone@example.org", account=None)
# Monday 2027-01-04 09:00 Toronto; Alice, Bob, Carol take one week each.
START = datetime(2027, 1, 4, 9, tzinfo=TORONTO)


def _rotation(weeks_per_shift: int = 1, start: datetime = START) -> Rotation:
    return Rotation(name="atc", members=(ALICE, BOB, CAROL), weeks_per_shift=weeks_per_shift, start=start)


def test_shift_on_finds_the_shift_starting_on_a_local_date_and_none_mid_shift() -> None:
    """A shift is named by its local start date; a date inside a shift starts none."""
    rotation = _rotation()

    shift = shift_on(rotation, date(2027, 1, 11))

    assert shift is not None
    assert (shift.person, shift.start, shift.end) == (
        BOB,
        datetime(2027, 1, 11, 9, tzinfo=TORONTO),
        datetime(2027, 1, 18, 9, tzinfo=TORONTO),
    )
    assert shift_on(rotation, date(2027, 1, 12)) is None


def test_a_whole_shift_override_replaces_only_its_shift() -> None:
    """Bob's week goes to Carol; Alice's week before and Carol's own week after are unchanged."""
    rotation = _rotation()
    overrides = {date(2027, 1, 11): Override(shift=date(2027, 1, 11), handovers=(Handover(None, CAROL),))}

    shifts = apply_overrides(rotation, shift_windows(rotation, START, 3), overrides)

    assert [(shift.person, shift.swapped_from) for shift in shifts] == [(ALICE, None), (CAROL, BOB), (CAROL, None)]
    assert assignee(rotation, datetime(2027, 1, 12, 12, tzinfo=TORONTO), overrides) == CAROL
    assert assignee(rotation, datetime(2027, 1, 18, 12, tzinfo=TORONTO), overrides) == CAROL
    assert assignee(rotation, datetime(2027, 1, 25, 12, tzinfo=TORONTO), overrides) == ALICE


def test_an_override_from_an_instant_splits_the_shift_in_progress() -> None:
    """A swap made on Wednesday covers Wednesday to the handover; Monday and Tuesday stay the scheduled member's."""
    rotation = _rotation()
    made = datetime(2027, 1, 13, 10, 30, tzinfo=TORONTO)
    overrides = {date(2027, 1, 11): Override(shift=date(2027, 1, 11), handovers=(Handover(made, ALICE),))}

    shifts = apply_overrides(rotation, (shift_at(rotation, made),), overrides)

    assert [(s.person, s.start, s.end, s.swapped_from) for s in shifts] == [
        (BOB, datetime(2027, 1, 11, 9, tzinfo=TORONTO), made, None),
        (ALICE, made, datetime(2027, 1, 18, 9, tzinfo=TORONTO), BOB),
    ]
    assert assignee(rotation, made - timedelta(minutes=1), overrides) == BOB
    assert assignee(rotation, made, overrides) == ALICE


def test_a_swap_back_keeps_who_covered_the_worked_part() -> None:
    """Carol took Bob's week whole, then Bob took it back on Wednesday: Monday to Wednesday stay Carol's."""
    rotation = _rotation()
    back = datetime(2027, 1, 13, 10, 30, tzinfo=TORONTO)
    overrides = {date(2027, 1, 11): Override(shift=date(2027, 1, 11), handovers=(Handover(None, CAROL), Handover(back, BOB)))}

    shifts = apply_overrides(rotation, (shift_at(rotation, back),), overrides)

    assert [(s.person, s.start, s.end, s.swapped_from) for s in shifts] == [
        (CAROL, datetime(2027, 1, 11, 9, tzinfo=TORONTO), back, BOB),
        (BOB, back, datetime(2027, 1, 18, 9, tzinfo=TORONTO), None),
    ]
    assert assignee(rotation, back - timedelta(minutes=1), overrides) == CAROL
    assert assignee(rotation, back, overrides) == BOB


def test_a_swap_back_to_the_scheduled_member_marks_nothing() -> None:
    """An override naming the scheduled member leaves the shift as computed, with no swap mark."""
    rotation = _rotation()
    overrides = {date(2027, 1, 4): Override(shift=date(2027, 1, 4), handovers=(Handover(None, ALICE),))}

    (shift,) = apply_overrides(rotation, (shift_at(rotation, START),), overrides)

    assert (shift.person, shift.swapped_from, shift.needs_attention) == (ALICE, None, False)


def test_an_override_naming_someone_off_the_roster_is_kept_flagged_and_not_applied() -> None:
    """A substitute who left the roster does not take the shift; the shift is flagged instead."""
    rotation = _rotation()
    overrides = {date(2027, 1, 4): Override(shift=date(2027, 1, 4), handovers=(Handover(None, GONE),))}

    (shift,) = apply_overrides(rotation, (shift_at(rotation, START),), overrides)

    assert (shift.person, shift.needs_attention) == (ALICE, True)
    assert assignee(rotation, START, overrides) == ALICE


def test_a_two_week_shift_is_replaced_whole_and_named_by_its_first_monday() -> None:
    """With two-week shifts, the override keyed by the shift's first day covers both weeks."""
    rotation = _rotation(weeks_per_shift=2)
    overrides = {date(2027, 1, 18): Override(shift=date(2027, 1, 18), handovers=(Handover(None, ALICE),))}

    assert shift_on(rotation, date(2027, 1, 25)) is None
    assert assignee(rotation, datetime(2027, 1, 19, 12, tzinfo=TORONTO), overrides) == ALICE
    assert assignee(rotation, datetime(2027, 1, 28, 12, tzinfo=TORONTO), overrides) == ALICE
    assert assignee(rotation, datetime(2027, 2, 1, 12, tzinfo=TORONTO), overrides) == CAROL


def test_an_override_across_the_november_change_keeps_the_local_handover() -> None:
    """The shift holding the end of daylight saving runs Monday 09:00 to Monday 09:00 local, 169 hours."""
    rotation = _rotation(start=datetime(2026, 10, 26, 9, tzinfo=TORONTO))
    day = date(2026, 11, 2)
    overrides = {day: Override(shift=day, handovers=(Handover(None, CAROL),))}
    before = datetime(2026, 10, 26, 9, tzinfo=TORONTO)

    shifts = apply_overrides(rotation, shift_windows(rotation, before, 2), overrides)
    swapped = next(shift for shift in shifts if shift.swapped_from is not None)

    assert (swapped.person, swapped.swapped_from) == (CAROL, BOB)
    assert swapped.start == datetime(2026, 11, 2, 9, tzinfo=TORONTO)
    assert swapped.end == datetime(2026, 11, 9, 9, tzinfo=TORONTO)
    assert swapped.end.astimezone(UTC) - swapped.start.astimezone(UTC) == timedelta(weeks=1)
    hour_before_handover = datetime(2026, 11, 9, 8, tzinfo=TORONTO)
    assert assignee(rotation, hour_before_handover, overrides) == CAROL
    assert assignee(rotation, hour_before_handover + timedelta(hours=1), overrides) == CAROL


def test_on_duty_and_coverage_resumes_read_the_substitute() -> None:
    """Without coverage hours the substitute is on duty all shift, and coverage never pauses."""
    rotation = _rotation()
    overrides = {date(2027, 1, 4): Override(shift=date(2027, 1, 4), handovers=(Handover(None, BOB),))}
    at = datetime(2027, 1, 6, 3, tzinfo=TORONTO)

    assert on_duty(rotation, at, overrides) == BOB
    assert on_duty(rotation, at) == ALICE
    assert coverage_resumes(rotation, at, overrides) is None
