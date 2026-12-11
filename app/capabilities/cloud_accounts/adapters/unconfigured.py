"""Cloud accounts source for a process with no organisation directory configured: never available."""

from collections.abc import Sequence

from capabilities.cloud_accounts.api import CloudAccounts
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult


class UnconfiguredCloudAccounts(CloudAccounts):
    """``CloudAccounts`` that reaches no directory: unavailable is an outcome, never an error."""

    def is_available(self) -> bool:
        """Never available: no directory backs it."""
        return False

    def active_accounts(self, included: Sequence[str], excluded: Sequence[str]) -> OperationResult[frozenset[str]]:
        """Return ``CLOUD_ACCOUNTS_UNAVAILABLE`` without reaching any directory."""
        return OperationResult.permanent_error(
            message="No organisation directory is configured",
            error_code=ErrorCode.CLOUD_ACCOUNTS_UNAVAILABLE,
        )
