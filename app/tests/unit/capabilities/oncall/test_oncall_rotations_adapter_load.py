"""Unit tests for loading the self-managed rotation files and answering from them.

The loader runs over real JSON files in a pytest ``tmp_path`` directory (the filesystem is its
edge). The source is built from loaded schedules with a fixed clock. Assertions are on the
schedules produced, the error messages (kept from the files' original format) and the results.
"""

import json
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from capabilities.oncall.adapters.rotations import RotationsSource, load_rotation_schedules
from capabilities.oncall.domain import ROTATIONS, Account, Coverage, OnCallPerson, SchedulePurpose, ScheduleReference
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus

pytestmark = pytest.mark.unit

START = datetime(2026, 1, 5, 9, tzinfo=UTC)


def _write(directory: Path, name: str, **overrides: Any) -> None:
    payload: dict[str, Any] = {
        "slack-usergroup-handle": "oncall-a",
        "slack-usergroup-name": "On-call A",
        "members": ["U1", "U2"],
        "purpose": "on_call",
        "time_zone": "UTC",
        "rotation_start": "2026-01-05T09:00:00",
    }
    payload.update(overrides)
    (directory / name).write_text(json.dumps(payload))


def _slack(member_id: str) -> OnCallPerson:
    return OnCallPerson(email=None, account=Account("slack", None, member_id))


def test_a_minimal_file_maps_to_a_schedule_of_one_weekly_rotation(tmp_path: Path) -> None:
    _write(tmp_path, "a.json")

    (schedule,) = load_rotation_schedules(tmp_path)

    assert schedule.reference == ScheduleReference(ROTATIONS, "oncall-a")
    assert schedule.name == "On-call A"
    (rotation,) = schedule.rotations
    assert rotation.members == (_slack("U1"), _slack("U2"))
    assert rotation.weeks_per_shift == 1
    assert schedule.purpose is SchedulePurpose.ON_CALL


def test_a_point_of_contact_file_keeps_its_purpose(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", purpose="point_of_contact")

    (schedule,) = load_rotation_schedules(tmp_path)

    assert schedule.purpose is SchedulePurpose.POINT_OF_CONTACT


def test_a_custom_file_keeps_its_shift_length_and_start(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", weeks_per_shift=2, rotation_start="2026-02-02T09:00:00")

    (schedule,) = load_rotation_schedules(tmp_path)

    assert schedule.rotations[0].weeks_per_shift == 2
    assert schedule.rotations[0].start == datetime(2026, 2, 2, 9, tzinfo=UTC)


def test_a_missing_directory_means_no_rotations(tmp_path: Path) -> None:
    assert load_rotation_schedules(tmp_path / "absent") == ()


def test_files_load_in_name_order_and_other_files_are_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "b.json", **{"slack-usergroup-handle": "b"})
    _write(tmp_path, "a.json", **{"slack-usergroup-handle": "a"})
    (tmp_path / "notes.txt").write_text("not a rotation")

    schedules = load_rotation_schedules(tmp_path)

    assert [schedule.reference.id for schedule in schedules] == ["a", "b"]


def test_duplicate_handles_fail_the_load_naming_them(tmp_path: Path) -> None:
    _write(tmp_path, "a.json")
    _write(tmp_path, "b.json")

    with pytest.raises(ValueError, match=r"duplicate slack-usergroup-handle values: \['oncall-a'\]"):
        load_rotation_schedules(tmp_path)


def test_invalid_json_fails_the_load_naming_the_file(tmp_path: Path) -> None:
    (tmp_path / "broken.json").write_text("{not json")

    with pytest.raises(ValueError, match=r"Invalid JSON in rotation_files/broken\.json"):
        load_rotation_schedules(tmp_path)


def test_a_rotation_start_with_a_utc_offset_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", rotation_start="2026-02-02T09:00:00-05:00")

    with pytest.raises(ValidationError, match="rotation_start is local time in time_zone; remove the UTC offset"):
        load_rotation_schedules(tmp_path)


@pytest.mark.parametrize("zone", ["Mars/Olympus_Mons", "../etc/passwd", "", "Etc/GMT+5", "Etc/UTC", "EST", "EST5EDT"])
def test_a_time_zone_that_is_not_an_iana_name_is_refused(tmp_path: Path, zone: str) -> None:
    _write(tmp_path, "a.json", time_zone=zone)

    with pytest.raises(ValidationError, match="time_zone must be an IANA time zone name"):
        load_rotation_schedules(tmp_path)


@pytest.mark.parametrize(
    ("overrides", "location"),
    [
        ({"time_zone": "Mars/Olympus_Mons"}, "time_zone"),
        ({"rotation_start": "2026-02-02T09:00:00-05:00"}, "rotation_start"),
        ({"surprise": 1}, "surprise"),
        ({"purpose": "pager"}, "purpose"),
    ],
)
def test_a_file_that_fails_validation_is_named_in_the_error(tmp_path: Path, overrides: dict[str, Any], location: str) -> None:
    _write(tmp_path, "a.json")
    _write(tmp_path, "b.json", **{"slack-usergroup-handle": "oncall-b", **overrides})

    with pytest.raises(ValidationError) as raised:
        load_rotation_schedules(tmp_path)

    assert raised.value.title == "rotation_files/b.json"
    assert "rotation_files/b.json" in str(raised.value)
    assert [error["loc"] for error in raised.value.errors()] == [(location,)]


@pytest.mark.parametrize("field", ["purpose", "time_zone", "rotation_start"])
def test_a_file_without_its_purpose_time_zone_or_start_is_refused(tmp_path: Path, field: str) -> None:
    payload = {"slack-usergroup-handle": "oncall-a", "slack-usergroup-name": "On-call A", "members": ["U1", "U2"]}
    payload |= {"purpose": "on_call", "time_zone": "UTC", "rotation_start": "2026-01-05T09:00:00"}
    del payload[field]
    (tmp_path / "a.json").write_text(json.dumps(payload))

    with pytest.raises(ValidationError, match=rf"{field}\n\s+Field required"):
        load_rotation_schedules(tmp_path)


@pytest.mark.parametrize(
    ("local_monday", "expected"),
    [((2027, 1, 11), "U1"), ((2027, 6, 7), "U2"), ((2027, 6, 14), "U1")],
)
async def test_a_rotation_hands_over_at_its_start_time_in_its_own_zone(
    tmp_path: Path, local_monday: tuple[int, int, int], expected: str
) -> None:
    vancouver = ZoneInfo("America/Vancouver")
    _write(tmp_path, "a.json", time_zone="America/Vancouver", rotation_start="2026-09-07T09:00:00")
    schedules = load_rotation_schedules(tmp_path)
    handover = datetime(*local_monday, 9, tzinfo=vancouver).astimezone(UTC)
    before = RotationsSource(schedules, clock=lambda: handover - timedelta(minutes=1))
    after = RotationsSource(schedules, clock=lambda: handover)

    previous = (await before.on_call_now(ScheduleReference(ROTATIONS, "oncall-a"))).data
    current = (await after.on_call_now(ScheduleReference(ROTATIONS, "oncall-a"))).data

    assert schedules[0].rotations[0].start == datetime(2026, 9, 7, 9, tzinfo=vancouver)
    assert current == (_slack(expected),)
    assert previous != current


def test_an_unknown_key_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", surprise=1)

    with pytest.raises(ValidationError, match="surprise"):
        load_rotation_schedules(tmp_path)


def test_a_handle_that_is_not_slack_safe_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", **{"slack-usergroup-handle": "Not Safe"})

    with pytest.raises(ValidationError, match="Slack-handle-safe"):
        load_rotation_schedules(tmp_path)


async def test_the_source_answers_who_is_on_call_from_the_loaded_files(tmp_path: Path) -> None:
    _write(tmp_path, "a.json")
    source = RotationsSource(load_rotation_schedules(tmp_path), clock=lambda: START + timedelta(weeks=1, hours=1))

    result = await source.on_call_now(ScheduleReference(ROTATIONS, "oncall-a"))

    assert result.status is OperationStatus.SUCCESS
    assert result.data == (_slack("U2"),)


async def test_the_source_returns_the_schedule_with_its_shifts(tmp_path: Path) -> None:
    _write(tmp_path, "a.json")
    source = RotationsSource(load_rotation_schedules(tmp_path), clock=lambda: START)

    result = await source.get_schedule(ScheduleReference(ROTATIONS, "oncall-a"), horizon_weeks=2)

    assert result.data is not None
    assert [shift.person for shift in result.data.shifts] == [_slack("U1"), _slack("U2")]


async def test_the_source_lists_the_loaded_references(tmp_path: Path) -> None:
    _write(tmp_path, "a.json")
    source = RotationsSource(load_rotation_schedules(tmp_path))

    result = await source.list_schedules()

    assert result.data == (ScheduleReference(ROTATIONS, "oncall-a"),)


async def test_the_source_answers_each_rotation_s_purpose_from_its_file(tmp_path: Path) -> None:
    _write(tmp_path, "a.json")
    _write(tmp_path, "b.json", **{"slack-usergroup-handle": "oncall-b", "purpose": "point_of_contact"})
    source = RotationsSource(load_rotation_schedules(tmp_path))

    on_call = await source.schedule_purpose(ScheduleReference(ROTATIONS, "oncall-a"))
    contact = await source.schedule_purpose(ScheduleReference(ROTATIONS, "oncall-b"))

    assert on_call.data is SchedulePurpose.ON_CALL
    assert contact.data is SchedulePurpose.POINT_OF_CONTACT


@pytest.mark.parametrize("call", ["on_call_now", "schedule_purpose", "coverage_resumes"])
async def test_an_unknown_rotation_is_not_found(call: str) -> None:
    source = RotationsSource(())
    reference = ScheduleReference(ROTATIONS, "nope")

    result = await getattr(source, call)(reference)

    assert result.status is OperationStatus.NOT_FOUND
    assert result.error_code == ErrorCode.NOT_FOUND


WEEKDAY_COVERAGE = {"weekdays": ["mon", "tue", "wed", "thu", "fri"], "start": "09:00", "end": "17:00"}


def test_coverage_and_member_zones_map_onto_the_rotation(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "a.json",
        coverage=WEEKDAY_COVERAGE,
        time_zone="America/Toronto",
        members=["U1", {"id": "U2", "time_zone": "America/Yellowknife"}],
    )

    (rotation,) = load_rotation_schedules(tmp_path)[0].rotations

    assert rotation.coverage == Coverage(weekdays=frozenset({1, 2, 3, 4, 5}), start=time(9), end=time(17))
    assert rotation.members == (_slack("U1"), _slack("U2"))
    assert rotation.member_zones == ((_slack("U2"), ZoneInfo("America/Yellowknife")),)


def test_a_file_without_coverage_covers_every_hour(tmp_path: Path) -> None:
    _write(tmp_path, "a.json")

    assert load_rotation_schedules(tmp_path)[0].rotations[0].coverage is None


@pytest.mark.parametrize(
    ("coverage", "message"),
    [
        ({**WEEKDAY_COVERAGE, "start": "17:00", "end": "09:00"}, "start before"),
        ({**WEEKDAY_COVERAGE, "weekdays": []}, "at least 1 item"),
        ({**WEEKDAY_COVERAGE, "weekdays": ["mon", "mon"]}, "more than once"),
        ({**WEEKDAY_COVERAGE, "weekdays": ["monday"]}, "weekdays"),
        ({**WEEKDAY_COVERAGE, "start": "09:00-05:00"}, "remove the UTC offset"),
        ({**WEEKDAY_COVERAGE, "surprise": 1}, "surprise"),
    ],
    ids=["end-before-start", "no-weekday", "repeated-weekday", "unknown-weekday", "offset", "unknown-key"],
)
def test_an_invalid_coverage_is_refused_naming_the_file(tmp_path: Path, coverage: dict[str, Any], message: str) -> None:
    _write(tmp_path, "a.json", coverage=coverage)

    with pytest.raises(ValidationError, match=message) as raised:
        load_rotation_schedules(tmp_path)

    assert raised.value.title == "rotation_files/a.json"


@pytest.mark.parametrize("zone", ["Mountain", "Etc/GMT+6", "MST"])
def test_a_member_zone_that_is_not_an_iana_place_is_refused(tmp_path: Path, zone: str) -> None:
    _write(tmp_path, "a.json", members=[{"id": "U1", "time_zone": zone}])

    with pytest.raises(ValidationError, match="time_zone must be an IANA time zone name"):
        load_rotation_schedules(tmp_path)


def test_a_person_given_two_different_zones_is_refused(tmp_path: Path) -> None:
    members = [{"id": "U1", "time_zone": "America/Regina"}, "U2", {"id": "U1", "time_zone": "America/Halifax"}]
    _write(tmp_path, "a.json", members=members)

    with pytest.raises(ValidationError, match="U1 is given more than one time zone"):
        load_rotation_schedules(tmp_path)


def test_a_person_listed_twice_with_one_zone_is_valid(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", time_zone="America/Toronto", members=["U1", "U2", {"id": "U1", "time_zone": "America/Toronto"}])

    (rotation,) = load_rotation_schedules(tmp_path)[0].rotations

    assert rotation.members == (_slack("U1"), _slack("U2"), _slack("U1"))


async def test_the_source_answers_nobody_outside_hours_and_when_coverage_resumes(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", coverage=WEEKDAY_COVERAGE, time_zone="America/Toronto", rotation_start="2027-01-04T09:00:00")
    toronto = ZoneInfo("America/Toronto")
    evening = datetime(2027, 1, 5, 18, tzinfo=toronto)
    reference = ScheduleReference(ROTATIONS, "oncall-a")
    source = RotationsSource(load_rotation_schedules(tmp_path), clock=lambda: evening)

    people = await source.on_call_now(reference)
    resumes = await source.coverage_resumes(reference)

    assert people.status is OperationStatus.SUCCESS
    assert people.data == ()
    assert resumes.data == datetime(2027, 1, 6, 9, tzinfo=toronto)


async def test_the_source_answers_no_resume_time_while_covered(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", coverage=WEEKDAY_COVERAGE, time_zone="America/Toronto", rotation_start="2027-01-04T09:00:00")
    morning = datetime(2027, 1, 5, 10, tzinfo=ZoneInfo("America/Toronto"))
    source = RotationsSource(load_rotation_schedules(tmp_path), clock=lambda: morning)

    resumes = await source.coverage_resumes(ScheduleReference(ROTATIONS, "oncall-a"))

    assert resumes.status is OperationStatus.SUCCESS
    assert resumes.data is None


def test_the_packaged_default_directory_loads_the_rotation_files_shipped_with_the_capability() -> None:
    schedules = load_rotation_schedules()

    purposes = {schedule.reference: schedule.purpose for schedule in schedules}
    assert purposes[ScheduleReference(ROTATIONS, "cl-atc-website")] is SchedulePurpose.POINT_OF_CONTACT
