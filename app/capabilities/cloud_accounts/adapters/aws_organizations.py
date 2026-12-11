"""AWS Organizations source of the cloud accounts capability: organisational units as account groups.

Reads through the tenant's organisations role (``[aws.tenant] org_role_arn``), listing each unit's
accounts and child units with the SDK paginators. An account is active when its ``State`` is
``ACTIVE`` (the ``Status`` field was retired in 2026). Every SDK error becomes a classified
``OperationResult``; nothing raises, so a caller can keep its last good read.
"""

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from botocore.exceptions import BotoCoreError, ClientError

from capabilities.cloud_accounts.api import CloudAccounts, MemberAccount
from capabilities.cloud_accounts.domain import collect_active_accounts
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from integrations.aws.client import classify_aws_error, get_aws_client
from integrations.aws.settings import get_aws_settings

if TYPE_CHECKING:
    from types_boto3_organizations.client import OrganizationsClient


class AwsOrganizationsAccounts(CloudAccounts):
    """``CloudAccounts`` over AWS Organizations, bounded per read."""

    def __init__(self, client: OrganizationsClient, *, max_groups: int, max_accounts: int) -> None:
        self._client = client
        self._max_groups = max_groups
        self._max_accounts = max_accounts

    def is_available(self) -> bool:
        """Always available: built only when an organisations role is configured."""
        return True

    def active_accounts(self, included: Sequence[str], excluded: Sequence[str]) -> OperationResult[frozenset[str]]:
        """Walk the included organisational units, skipping the excluded ones and their subtrees."""
        return collect_active_accounts(
            included,
            excluded,
            child_groups=self._child_units,
            member_accounts=self._member_accounts,
            max_groups=self._max_groups,
            max_accounts=self._max_accounts,
        )

    def _child_units(self, parent: str) -> OperationResult[tuple[str, ...]]:
        def read() -> tuple[str, ...]:
            pages = self._client.get_paginator("list_organizational_units_for_parent").paginate(ParentId=parent)
            return tuple(unit["Id"] for page in pages for unit in page["OrganizationalUnits"])

        return _call("list_organizational_units_for_parent", read)

    def _member_accounts(self, parent: str) -> OperationResult[tuple[MemberAccount, ...]]:
        def read() -> tuple[MemberAccount, ...]:
            pages = self._client.get_paginator("list_accounts_for_parent").paginate(ParentId=parent)
            return tuple(
                MemberAccount(account["Id"], active=account.get("State") == "ACTIVE")
                for page in pages
                for account in page["Accounts"]
            )

        return _call("list_accounts_for_parent", read)


def _call[T](operation: str, read: Callable[[], T]) -> OperationResult[T]:
    """Run one paginated read; a classified SDK error is its status, an unclassified one permanent."""
    try:
        return OperationResult.success(data=read())
    except (ClientError, BotoCoreError) as exc:
        status, code = _classify(exc)
        return OperationResult.error(status, f"AWS Organizations {operation} failed", code)


def _classify(exc: ClientError | BotoCoreError) -> tuple[OperationStatus, str | None]:
    try:
        status, code, _ = classify_aws_error(exc)
    except ClientError as unclassified:
        error: Any = unclassified.response.get("Error", {})
        return OperationStatus.PERMANENT_ERROR, error.get("Code")
    return status, code


def organisations_role() -> str:
    """Return the tenant's organisations role, empty when no tenant or no role is configured."""
    tenant = get_aws_settings().tenant
    return tenant.org_role_arn if tenant is not None else ""


def build_aws_organizations_accounts(role_arn: str, *, max_groups: int, max_accounts: int) -> AwsOrganizationsAccounts:
    """Build the source over an organizations client holding the role's credentials."""
    client = get_aws_client("organizations", role_arn=role_arn)
    return AwsOrganizationsAccounts(client, max_groups=max_groups, max_accounts=max_accounts)
