"""Unit tests for the account-group walk that answers which active accounts sit under a set of groups.

The walk runs over two in-test listers backed by a dictionary tree (group to child groups, group to
member accounts), so each case states the organisation shape it reads. Assertions are on the
returned account set or the failed result's status and code; a lister's failure must surface
unchanged and a bound must fail the whole read rather than truncate it. Each lister is asked for
at most one item more than the walk's remaining budget, which the last test records.
"""

from collections.abc import Mapping

import pytest

from capabilities.cloud_accounts.api import MemberAccount
from capabilities.cloud_accounts.domain import collect_active_accounts
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus

pytestmark = pytest.mark.unit

_CHILDREN: Mapping[str, tuple[str, ...]] = {
    "workloads": ("team-a", "team-b"),
    "team-a": ("team-a-nested",),
    "team-b": (),
    "team-a-nested": (),
    "sandbox": (),
}
_MEMBERS: Mapping[str, tuple[MemberAccount, ...]] = {
    "workloads": (MemberAccount("100000000001", active=True),),
    "team-a": (MemberAccount("100000000002", active=True), MemberAccount("100000000003", active=False)),
    "team-b": (MemberAccount("100000000004", active=True),),
    "team-a-nested": (MemberAccount("100000000005", active=True),),
    "sandbox": (MemberAccount("100000000009", active=True),),
}


def _children(group: str, limit: int) -> OperationResult[tuple[str, ...]]:
    return OperationResult.success(data=_CHILDREN[group][:limit])


def _members(group: str, limit: int) -> OperationResult[tuple[MemberAccount, ...]]:
    return OperationResult.success(data=_MEMBERS[group][:limit])


def _collect(
    included: tuple[str, ...], excluded: tuple[str, ...] = (), *, max_groups: int = 50, max_accounts: int = 50
) -> OperationResult[frozenset[str]]:
    return collect_active_accounts(
        included,
        excluded,
        child_groups=_children,
        member_accounts=_members,
        max_groups=max_groups,
        max_accounts=max_accounts,
    )


def test_an_included_group_yields_the_active_accounts_of_its_whole_subtree() -> None:
    result = _collect(("workloads",))

    assert result.data == frozenset({"100000000001", "100000000002", "100000000004", "100000000005"})


def test_an_account_that_is_not_active_is_left_out() -> None:
    result = _collect(("team-a",))

    assert result.data == frozenset({"100000000002", "100000000005"})


def test_an_excluded_group_removes_its_whole_subtree() -> None:
    result = _collect(("workloads",), ("team-a",))

    assert result.data == frozenset({"100000000001", "100000000004"})


def test_a_group_both_included_and_excluded_is_excluded() -> None:
    result = _collect(("sandbox", "team-b"), ("sandbox",))

    assert result.data == frozenset({"100000000004"})


def test_a_group_included_twice_or_nested_in_another_is_read_once() -> None:
    reads: list[str] = []

    def counting_members(group: str, limit: int) -> OperationResult[tuple[MemberAccount, ...]]:
        reads.append(group)
        return _members(group, limit)

    collect_active_accounts(
        ("workloads", "team-a", "workloads"),
        (),
        child_groups=_children,
        member_accounts=counting_members,
        max_groups=50,
        max_accounts=50,
    )

    assert sorted(reads) == ["team-a", "team-a-nested", "team-b", "workloads"]


def test_no_included_group_yields_no_account() -> None:
    assert _collect(()).data == frozenset()


def test_more_groups_than_the_bound_fail_the_whole_read() -> None:
    result = _collect(("workloads",), max_groups=3)

    assert (result.status, result.error_code, result.data) == (
        OperationStatus.PERMANENT_ERROR,
        ErrorCode.CLOUD_ACCOUNTS_LIMIT_EXCEEDED,
        None,
    )


def test_more_accounts_than_the_bound_fail_the_whole_read() -> None:
    result = _collect(("workloads",), max_accounts=4)

    assert (result.status, result.error_code) == (
        OperationStatus.PERMANENT_ERROR,
        ErrorCode.CLOUD_ACCOUNTS_LIMIT_EXCEEDED,
    )


def test_a_lister_failure_is_returned_unchanged() -> None:
    def throttled(group: str, limit: int) -> OperationResult[tuple[str, ...]]:
        return OperationResult.transient_error(message="slow down", error_code=ErrorCode.RATE_LIMITED, retry_after=2)

    result = collect_active_accounts(
        ("workloads",), (), child_groups=throttled, member_accounts=_members, max_groups=50, max_accounts=50
    )

    assert (result.status, result.error_code, result.retry_after, result.data) == (
        OperationStatus.TRANSIENT_ERROR,
        ErrorCode.RATE_LIMITED,
        2,
        None,
    )


def test_each_account_listing_asks_for_one_more_than_the_remaining_budget() -> None:
    limits: list[tuple[str, int]] = []

    def recording(group: str, limit: int) -> OperationResult[tuple[MemberAccount, ...]]:
        limits.append((group, limit))
        return _members(group, limit)

    collect_active_accounts(("team-a",), (), child_groups=_children, member_accounts=recording, max_groups=50, max_accounts=5)

    assert limits == [("team-a", 6), ("team-a-nested", 4)]
