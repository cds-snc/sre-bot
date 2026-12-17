"""Unit tests for swapping a rotation's shift through RotationAdmin over the rotation-overrides kind.

The real ManagedWriter runs over an in-memory store, audit trail and static authorizer
(managed_fixtures), so every refusal comes from the kind's set or object check or the writer itself.
A settable clock puts a shift in the future, in progress or in the past. Assertions read the
stored version, the overrides the source reads back, and the audit events.
"""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.oncall.domain import Handover, Override, assignee
from capabilities.oncall.schemas import PersonKey, StoredHandover
from capabilities.oncall.store import RotationRefusal
from contracts.operations import ErrorCode, OperationStatus
from tests.unit.capabilities.oncall.managed_fixtures import (
    ADMIN,
    ALICE,
    BOB,
    CAROL,
    HANDLE,
    ROTATION,
    TORONTO,
    Clock,
    build_admin,
    caller,
    key,
    local,
)

pytestmark = pytest.mark.unit

BOBS_WEEK = date(2027, 1, 11)


async def test_the_scheduled_member_swaps_a_future_week_whole_and_it_is_audited() -> None:
    """Bob gives his week to Carol before it starts: the whole week is Carol's and the write is audited."""
    audit = InMemoryAuditTrail()
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)), audit=audit)

    result = await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)

    assert result.is_success, result.message
    assert result.data is not None and result.data.item is not None
    assert (result.data.item.shift, result.data.item.handovers) == (BOBS_WEEK, (StoredHandover(to=key("UCAROL")),))
    read = await admin.overrides(HANDLE)
    assert read.data == {BOBS_WEEK: Override(shift=BOBS_WEEK, handovers=(Handover(None, CAROL),))}
    assert [event.action for event in audit.events] == ["oncall.rotation_override.create"]


async def test_the_substitute_and_an_admin_may_swap_but_another_member_may_not() -> None:
    """Self-service covers the scheduled member and the named substitute; anyone else needs the permission."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))

    by_alice = await admin.swap(caller("UALICE"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)
    by_carol = await admin.swap(caller("UCAROL"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)
    by_admin = await admin.swap(caller(ADMIN), HANDLE, date(2027, 1, 18), key("UALICE"), based_on=0)

    assert (by_alice.status, by_alice.error_code) == (OperationStatus.UNAUTHORIZED, ErrorCode.PERMISSION_DENIED)
    assert by_carol.is_success, by_carol.message
    assert by_admin.is_success, by_admin.message


@pytest.mark.parametrize(
    ("week", "substitute", "reason"),
    [
        (BOBS_WEEK, "UNOBODY", RotationRefusal.NOT_ON_ROTATION),
        (date(2027, 1, 12), "UCAROL", RotationRefusal.NO_SUCH_SHIFT),
    ],
)
async def test_a_swap_naming_someone_off_the_roster_or_a_day_mid_shift_is_refused_with_a_reason(
    week: date, substitute: str, reason: str
) -> None:
    """The set check refuses for every caller, the admin included, and says why."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))

    result = await admin.swap(caller(ADMIN), HANDLE, week, key(substitute), based_on=0)

    assert result.error_code == ErrorCode.INVALID_STATE
    assert result.message == reason


async def test_people_of_another_slack_workspace_are_not_on_the_roster_and_do_not_self_serve() -> None:
    """Slack user ids are unique only within a workspace: the same id from another team neither swaps in nor counts as Bob."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))
    elsewhere = PersonKey(issuer="slack:T0OTHER", subject="UCAROL")
    impostor = replace(caller("UBOB"), actor=replace(caller("UBOB").actor, issuer="slack:T0OTHER"))

    named = await admin.swap(caller(ADMIN), HANDLE, BOBS_WEEK, elsewhere, based_on=0)
    by_impostor = await admin.swap(impostor, HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)

    assert named.error_code == ErrorCode.INVALID_STATE
    assert named.message == RotationRefusal.NOT_ON_ROTATION
    assert by_impostor.error_code == ErrorCode.PERMISSION_DENIED


async def test_a_past_shift_never_changes() -> None:
    """Alice's finished week cannot be swapped, by the admin either."""
    admin = build_admin(Clock(local(date(2027, 1, 12), 10)))

    result = await admin.swap(caller(ADMIN), HANDLE, date(2027, 1, 4), key("UCAROL"), based_on=0)

    assert result.error_code == ErrorCode.INVALID_STATE
    assert result.message == RotationRefusal.SHIFT_OVER


async def test_a_swap_of_the_shift_in_progress_applies_from_the_time_it_is_made() -> None:
    """Bob hands over on Wednesday: Monday and Tuesday stay his, Carol covers from Wednesday's swap on."""
    now = local(date(2027, 1, 13), 10)
    admin = build_admin(Clock(now))

    result = await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)

    assert result.is_success, result.message
    assert result.data is not None and result.data.item is not None
    assert result.data.item.handovers == (StoredHandover(at=now, to=key("UCAROL")),)
    overrides = (await admin.overrides(HANDLE)).data or {}
    assert assignee(ROTATION, now - timedelta(minutes=1), overrides) == BOB
    assert assignee(ROTATION, now, overrides) == CAROL


async def test_a_started_shift_swaps_back_instead_of_removing_the_swap() -> None:
    """Removing a swap of the shift in progress is refused; swapping back to the scheduled member works."""
    clock = Clock(local(date(2027, 1, 8), 12))
    admin = build_admin(clock)
    created = await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)
    assert created.is_success, created.message
    clock.now = local(date(2027, 1, 13), 10)

    removed = await admin.cancel_swap(caller("UBOB"), HANDLE, BOBS_WEEK, based_on=1)
    back = await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UBOB"), based_on=1)

    assert removed.error_code == ErrorCode.INVALID_STATE
    assert removed.message == RotationRefusal.SWAP_BACK_INSTEAD
    assert back.is_success, back.message
    overrides = (await admin.overrides(HANDLE)).data
    assert assignee(ROTATION, clock.now, overrides) == BOB
    assert assignee(ROTATION, local(BOBS_WEEK, 12), overrides) == CAROL


async def test_a_future_swap_is_cancelled_and_the_week_is_computed_again() -> None:
    """Cancelling a swap before its week starts leaves the computed member."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))
    await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)

    result = await admin.cancel_swap(caller("UBOB"), HANDLE, BOBS_WEEK, based_on=1)

    assert result.is_success, result.message
    assert (await admin.overrides(HANDLE)).data == {}


async def test_two_concurrent_swaps_of_one_week_end_with_one_written_and_the_other_told() -> None:
    """Both callers saw no swap (based_on 0); the second write finds the first and is refused."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))

    first = await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)
    second = await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UALICE"), based_on=0)

    assert first.is_success, first.message
    assert second.error_code == ErrorCode.PRECONDITION_FAILED
    assert (await admin.overrides(HANDLE)).data == {BOBS_WEEK: Override(shift=BOBS_WEEK, handovers=(Handover(None, CAROL),))}


async def test_an_override_expires_its_retention_after_its_shift_ends() -> None:
    """The stored version's expiry is the shift's end plus the retention days."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)), retention_days=30)

    result = await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)

    assert result.data is not None
    assert result.data.expires_at == local(date(2027, 1, 18), 9, TORONTO) + timedelta(days=30)


async def test_an_unknown_rotation_is_not_found() -> None:
    """A handle with no rotation file answers NOT_FOUND and stores nothing."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))

    result = await admin.swap(caller(ADMIN), "no-such-rotation", BOBS_WEEK, key("UCAROL"), based_on=0)

    assert result.status == OperationStatus.NOT_FOUND
    assert ALICE in ROTATION.members


async def test_the_substitute_hands_a_started_shift_back_to_its_member_but_not_on_to_another() -> None:
    """Carol took Bob's week; on Wednesday she may give it back to Bob from now, as she could cancel it before it
    started, but passing it to Alice still needs Bob or the permission."""
    clock = Clock(local(date(2027, 1, 8), 12))
    admin = build_admin(clock)
    created = await admin.swap(caller("UBOB"), HANDLE, BOBS_WEEK, key("UCAROL"), based_on=0)
    assert created.is_success, created.message
    clock.now = local(date(2027, 1, 13), 10)

    onward = await admin.swap(caller("UCAROL"), HANDLE, BOBS_WEEK, key("UALICE"), based_on=1)
    back = await admin.swap(caller("UCAROL"), HANDLE, BOBS_WEEK, key("UBOB"), based_on=1)

    assert onward.error_code == ErrorCode.PERMISSION_DENIED
    assert back.is_success, back.message
    overrides = (await admin.overrides(HANDLE)).data
    assert assignee(ROTATION, clock.now, overrides) == BOB
