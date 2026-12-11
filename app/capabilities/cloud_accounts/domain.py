"""The account-group walk: active accounts under included groups, outside excluded subtrees.

Vendor-neutral: an account group is an AWS organisational unit, an Azure management group or a
GCP folder, named by its id. The walk reads each group's member accounts, then its child groups,
breadth first, and reads a group once however often it is reached. A read past either bound fails
whole, never as a truncated success, because a caller would act on a list silently cut short. Each
lister is asked for at most one item more than the remaining budget, so it stops paging as soon as
the bound is passed.
"""

from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult


@dataclass(frozen=True)
class MemberAccount:
    """An account directly in a group; ``active`` is false for an account suspended, closing or closed."""

    account_id: str
    active: bool


type GroupLister = Callable[[str, int], OperationResult[tuple[str, ...]]]
"""Lists a group's child groups, at most the given number."""
type AccountLister = Callable[[str, int], OperationResult[tuple[MemberAccount, ...]]]
"""Lists a group's member accounts, at most the given number."""


def collect_active_accounts(
    included: Sequence[str],
    excluded: Sequence[str],
    *,
    child_groups: GroupLister,
    member_accounts: AccountLister,
    max_groups: int,
    max_accounts: int,
) -> OperationResult[frozenset[str]]:
    """Return the ids of the active accounts under ``included``, skipping every ``excluded`` subtree.

    A lister's failure is returned with its status, code and retry hint. More than ``max_groups``
    groups read or ``max_accounts`` accounts listed is ``CLOUD_ACCOUNTS_LIMIT_EXCEEDED``.
    """
    skipped = frozenset(excluded)
    pending = deque(group for group in included if group not in skipped)
    seen: set[str] = set()
    listed = 0
    active: set[str] = set()
    while pending:
        group = pending.popleft()
        if group in seen:
            continue
        seen.add(group)
        if len(seen) > max_groups:
            return _limit_exceeded(f"more than {max_groups} account groups")
        accounts = member_accounts(group, max_accounts - listed + 1)
        if not accounts.is_success:
            return _failed(accounts)
        members = accounts.data or ()
        listed += len(members)
        if listed > max_accounts:
            return _limit_exceeded(f"more than {max_accounts} accounts")
        active.update(account.account_id for account in members if account.active)
        children = child_groups(group, max_groups + 1)
        if not children.is_success:
            return _failed(children)
        pending.extend(child for child in children.data or () if child not in skipped)
    return OperationResult.success(data=frozenset(active))


def _limit_exceeded(what: str) -> OperationResult[frozenset[str]]:
    return OperationResult.permanent_error(
        message=f"The read reached {what}; raise the [cloud_accounts] bound or narrow the groups",
        error_code=ErrorCode.CLOUD_ACCOUNTS_LIMIT_EXCEEDED,
    )


def _failed[T](result: OperationResult[T]) -> OperationResult[frozenset[str]]:
    return OperationResult.error(
        result.status,
        result.message or "The account-group read failed",
        result.error_code,
        result.retry_after,
    )
