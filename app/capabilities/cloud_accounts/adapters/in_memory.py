"""In-memory cloud accounts source for tests and local runs, with the real source's observable rules.

Available, it walks a seeded tree (group to child groups, group to member accounts) through the
capability's real walk, or answers a scripted result; unavailable, it answers
``CLOUD_ACCOUNTS_UNAVAILABLE`` like the unconfigured source. Every read is recorded.
"""

from collections.abc import Mapping, Sequence

from capabilities.cloud_accounts.api import CloudAccounts, MemberAccount
from capabilities.cloud_accounts.domain import collect_active_accounts
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult


class InMemoryCloudAccounts(CloudAccounts):
    """``CloudAccounts`` over a seeded group tree or a scripted result, recording each read."""

    def __init__(
        self,
        children: Mapping[str, Sequence[str]] | None = None,
        members: Mapping[str, Sequence[MemberAccount]] | None = None,
        *,
        available: bool = True,
        result: OperationResult[frozenset[str]] | None = None,
        max_groups: int = 200,
        max_accounts: int = 1000,
    ) -> None:
        self._children = {group: tuple(kids) for group, kids in (children or {}).items()}
        self._members = {group: tuple(accounts) for group, accounts in (members or {}).items()}
        self._available = available
        self._result = result
        self._max_groups = max_groups
        self._max_accounts = max_accounts
        self.reads: list[tuple[tuple[str, ...], tuple[str, ...]]] = []

    def is_available(self) -> bool:
        """Return the availability the fake was built with."""
        return self._available

    def active_accounts(self, included: Sequence[str], excluded: Sequence[str]) -> OperationResult[frozenset[str]]:
        """Record the read, then answer as the real source would over the seeded tree."""
        self.reads.append((tuple(included), tuple(excluded)))
        if not self._available:
            return OperationResult.permanent_error(
                message="No organisation directory is configured",
                error_code=ErrorCode.CLOUD_ACCOUNTS_UNAVAILABLE,
            )
        if self._result is not None:
            return self._result
        return collect_active_accounts(
            included,
            excluded,
            child_groups=lambda group, limit: OperationResult.success(data=self._children.get(group, ())[:limit]),
            member_accounts=lambda group, limit: OperationResult.success(data=self._members.get(group, ())[:limit]),
            max_groups=self._max_groups,
            max_accounts=self._max_accounts,
        )
