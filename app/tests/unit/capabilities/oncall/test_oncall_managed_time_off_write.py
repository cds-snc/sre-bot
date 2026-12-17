"""Unit tests for declaring time off through RotationAdmin over the time-off kind.

The real ManagedWriter runs over in-memory fakes (managed_fixtures), with generated ids taken from a
fixed queue so keys are predictable. Expiries are compared with instants built from ``ZoneInfo``;
Carol works from Halifax, so her day ends an hour before Toronto's.
"""

from datetime import date

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.oncall.store import RotationRefusal
from contracts.operations import ErrorCode, OperationStatus
from tests.unit.capabilities.oncall.managed_fixtures import (
    ADMIN,
    TORONTO,
    Clock,
    build_admin,
    caller,
    key,
    local,
)

pytestmark = pytest.mark.unit


async def test_a_member_declares_time_off_as_an_inclusive_range_that_expires_with_its_shift_week() -> None:
    """Carol's Tuesday to Wednesday falls in Bob's week; the item expires at that week's handover."""
    audit = InMemoryAuditTrail()
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)), audit=audit)

    result = await admin.add_time_off(caller("UCAROL"), key("UCAROL"), date(2027, 1, 12), date(2027, 1, 13))

    assert result.is_success, result.message
    assert result.data is not None and result.data.item is not None
    assert (result.data.key.scope, result.data.key.item_id) == ("members", "a1")
    assert (result.data.item.first_day, result.data.item.last_day) == (date(2027, 1, 12), date(2027, 1, 13))
    assert result.data.expires_at == local(date(2027, 1, 18), 9, TORONTO)
    assert [event.action for event in audit.events] == ["oncall.time_off.create"]


async def test_time_off_ending_on_the_last_day_of_a_week_expires_with_that_week() -> None:
    """A last day on the Sunday before a Monday handover still belongs to the week it ends."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))

    result = await admin.add_time_off(caller("UCAROL"), key("UCAROL"), date(2027, 1, 15), date(2027, 1, 17))

    assert result.data is not None
    assert result.data.expires_at == local(date(2027, 1, 18), 9, TORONTO)


async def test_time_off_is_listed_per_member_and_removed_by_its_member() -> None:
    """Listing names each member's own items; the member removes theirs."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))
    await admin.add_time_off(caller("UCAROL"), key("UCAROL"), date(2027, 1, 12), date(2027, 1, 13))
    await admin.add_time_off(caller("UBOB"), key("UBOB"), date(2027, 1, 20), date(2027, 1, 20))

    carols = await admin.list_time_off(key("UCAROL"))
    removed = await admin.remove_time_off(caller("UCAROL"), "a1", based_on=1)

    assert [version.key.item_id for version in carols.data or ()] == ["a1"]
    assert removed.is_success, removed.message
    assert [version.key.item_id for version in (await admin.list_time_off(None)).data or ()] == ["a2"]


async def test_someone_else_needs_the_permission_to_declare_a_members_time_off() -> None:
    """Bob may not declare Carol's time off; the admin may."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))

    by_bob = await admin.add_time_off(caller("UBOB"), key("UCAROL"), date(2027, 1, 12), date(2027, 1, 13))
    by_admin = await admin.add_time_off(caller(ADMIN), key("UCAROL"), date(2027, 1, 12), date(2027, 1, 13))

    assert (by_bob.status, by_bob.error_code) == (OperationStatus.UNAUTHORIZED, ErrorCode.PERMISSION_DENIED)
    assert by_admin.is_success, by_admin.message


@pytest.mark.parametrize(
    ("member", "first", "last", "code", "reason"),
    [
        ("UCAROL", date(2027, 1, 13), date(2027, 1, 12), ErrorCode.INVALID_REQUEST, "not valid"),
        ("UCAROL", date(2027, 1, 4), date(2027, 1, 5), ErrorCode.INVALID_STATE, RotationRefusal.TIME_OFF_ENDED),
        ("UNOBODY", date(2027, 1, 12), date(2027, 1, 13), ErrorCode.INVALID_STATE, RotationRefusal.MEMBER_ON_NO_ROTATION),
    ],
)
async def test_an_inverted_ended_or_unrostered_time_off_is_refused_with_a_reason(
    member: str, first: date, last: date, code: ErrorCode, reason: str
) -> None:
    """The model refuses an inverted range; the set check an ended one or a member on no rotation."""
    admin = build_admin(Clock(local(date(2027, 1, 6), 12)))

    result = await admin.add_time_off(caller(ADMIN), key(member), first, last)

    assert result.error_code == code
    assert reason in (result.message or "")
