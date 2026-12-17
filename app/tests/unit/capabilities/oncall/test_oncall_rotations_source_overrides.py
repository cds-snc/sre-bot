"""Unit tests for the rotations source answering with stored overrides applied.

The source reads overrides through a RotationAdmin over in-memory managed content (managed_fixtures),
the same reader providers wire when [oncall] managed_overrides is on; without a reader it is the
switch off. A failing reader is a small local class returning an error. A stored body is corrupted
in the record store directly to show the invalid item is skipped. Log events are captured to check
their names and that they carry the handle and dates only.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import date

import pytest
from structlog.testing import capture_logs

from capabilities.managed_content.store import managed_content_table
from capabilities.oncall.adapters.rotations import RotationsSource
from capabilities.oncall.domain import ROTATIONS, Override, Schedule, SchedulePurpose, ScheduleReference
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.records import RecordQuery
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.unit.capabilities.oncall.managed_fixtures import (
    ALICE,
    BOB,
    CAROL,
    HANDLE,
    ROTATION,
    Clock,
    build_admin,
    caller,
    key,
    local,
)

pytestmark = pytest.mark.unit

REFERENCE = ScheduleReference(ROTATIONS, HANDLE)
SCHEDULE = Schedule(REFERENCE, ROTATION.name, (ROTATION,), (), purpose=SchedulePurpose.POINT_OF_CONTACT)
BOBS_WEEK = date(2027, 1, 11)
# Tuesday of Bob's week at noon, inside the coverage hours of every member.
DURING = local(date(2027, 1, 12), 12)


class _FailingReader:
    """Answers every read with a transient error."""

    async def overrides(self, handle: str) -> OperationResult[Mapping[date, Override]]:
        return OperationResult.error(OperationStatus.TRANSIENT_ERROR, "store unavailable", ErrorCode.CONNECTION_ERROR)


async def _swapped(records: InMemoryRecordStore | None = None):  # type: ignore[no-untyped-def]
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)), records=records)
    await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)
    return admin


async def test_with_the_switch_off_the_source_reads_no_override() -> None:
    """No reader is wired: Bob's week stays Bob's even though a swap is stored."""
    await _swapped()
    source = RotationsSource((SCHEDULE,), clock=lambda: DURING)

    assert (await source.on_call_now(REFERENCE)).data == (BOB,)


async def test_with_the_switch_on_on_call_now_and_the_schedule_apply_the_swap() -> None:
    """Carol answers for Bob's week; the schedule marks the week as swapped from Bob, other weeks unchanged."""
    source = RotationsSource((SCHEDULE,), clock=lambda: DURING, overrides=await _swapped())

    now = await source.on_call_now(REFERENCE)
    schedule = await source.get_schedule(REFERENCE, horizon_weeks=2)

    assert now.data == (CAROL,)
    assert schedule.data is not None
    assert [(s.person, s.swapped_from) for s in schedule.data.shifts] == [(CAROL, BOB), (CAROL, None), (ALICE, None)]
    assert (await source.coverage_resumes(REFERENCE)).data is None


async def test_a_read_failure_answers_the_computed_rotation_with_a_warning() -> None:
    """The store being down never empties the group: Bob is answered and a WARNING names the rotation."""
    source = RotationsSource((SCHEDULE,), clock=lambda: DURING, overrides=_FailingReader())

    with capture_logs() as logs:
        result = await source.on_call_now(REFERENCE)

    assert result.data == (BOB,)
    [warning] = [log for log in logs if log["log_level"] == "warning"]
    assert (warning["event"], warning["rotation"]) == ("oncall_overrides_unavailable", HANDLE)


async def test_an_invalid_stored_override_is_skipped() -> None:
    """A stored body the model cannot read is not applied; the computed member answers."""
    records = InMemoryRecordStore()
    admin = await _swapped(records)
    table = managed_content_table("sre_bot_managed_content_expiring")
    [stored] = records.query(table, RecordQuery(partition=f"oncall/rotation-overrides#{HANDLE}")).data or []
    records.put(table, stored | {"body": {"shift": "not a date"}})
    source = RotationsSource((SCHEDULE,), clock=lambda: DURING, overrides=admin)

    assert (await source.on_call_now(REFERENCE)).data == (BOB,)


async def test_an_override_naming_someone_off_the_roster_is_flagged_not_applied() -> None:
    """A substitute who left the roster leaves the week to its member, flags it and logs ids and dates only."""
    roster = (ALICE, BOB)
    shrunk = Schedule(REFERENCE, ROTATION.name, (replace(ROTATION, members=roster),), (), SchedulePurpose.POINT_OF_CONTACT)
    source = RotationsSource((shrunk,), clock=lambda: DURING, overrides=await _swapped())

    with capture_logs() as logs:
        schedule = await source.get_schedule(REFERENCE, horizon_weeks=1)

    assert schedule.data is not None
    assert [(s.person, s.needs_attention) for s in schedule.data.shifts] == [(BOB, True), (ALICE, False)]
    [warning] = [log for log in logs if log["log_level"] == "warning"]
    assert warning["event"] == "oncall_override_member_not_on_roster"
    assert (warning["rotation"], warning["shift"]) == (HANDLE, "2027-01-11")
    assert "carol" not in str(warning).lower()
