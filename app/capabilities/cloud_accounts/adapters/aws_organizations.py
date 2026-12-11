"""AWS Organizations source of the cloud accounts capability: organisational units as account groups.

Reads through the tenant's organisations role (``[aws.tenant] org_role_arn``), listing each unit's
accounts and child units with the SDK paginators, which fetch pages lazily, so a listing stops as
soon as it passes the walk's budget. The client is built for each read: assuming the role is part of the read, so a
refused or failed assumption is a classified result, and the assumed credentials never outlive
one read. An account is active when its ``State`` is ``ACTIVE`` (the ``Status`` field was retired
in 2026). Every SDK error becomes a classified ``OperationResult`` keeping the shared retry hint;
nothing raises, so a caller can keep its last good read.
"""

from collections.abc import Callable, Sequence
from itertools import islice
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
    """``CloudAccounts`` over AWS Organizations, bounded per read, with a client built per read."""

    def __init__(self, client_factory: Callable[[], OrganizationsClient], *, max_groups: int, max_accounts: int) -> None:
        self._client_factory = client_factory
        self._max_groups = max_groups
        self._max_accounts = max_accounts

    def is_available(self) -> bool:
        """Always available: built only when an organisations role is configured."""
        return True

    def active_accounts(self, included: Sequence[str], excluded: Sequence[str]) -> OperationResult[frozenset[str]]:
        """Assume the role, then walk the included organisational units, skipping the excluded subtrees."""
        built = _call("assume the organisations role", self._client_factory)
        if not built.is_success or built.data is None:
            return OperationResult.error(built.status, built.message or "", built.error_code, built.retry_after)
        client = built.data
        return collect_active_accounts(
            included,
            excluded,
            child_groups=lambda parent, limit: _child_units(client, parent, limit),
            member_accounts=lambda parent, limit: _member_accounts(client, parent, limit),
            max_groups=self._max_groups,
            max_accounts=self._max_accounts,
        )


def _child_units(client: OrganizationsClient, parent: str, limit: int) -> OperationResult[tuple[str, ...]]:
    def read() -> tuple[str, ...]:
        pages = client.get_paginator("list_organizational_units_for_parent").paginate(ParentId=parent)
        return tuple(islice((unit["Id"] for page in pages for unit in page["OrganizationalUnits"]), limit))

    return _call("list_organizational_units_for_parent", read)


def _member_accounts(client: OrganizationsClient, parent: str, limit: int) -> OperationResult[tuple[MemberAccount, ...]]:
    def read() -> tuple[MemberAccount, ...]:
        pages = client.get_paginator("list_accounts_for_parent").paginate(ParentId=parent)
        accounts = (account for page in pages for account in page["Accounts"])
        members = (MemberAccount(account["Id"], active=account.get("State") == "ACTIVE") for account in accounts)
        return tuple(islice(members, limit))

    return _call("list_accounts_for_parent", read)


def _call[T](operation: str, read: Callable[[], T]) -> OperationResult[T]:
    """Run one SDK step; a classified error keeps its status and retry hint, an unclassified one is permanent."""
    try:
        return OperationResult.success(data=read())
    except (ClientError, BotoCoreError) as exc:
        status, code, retry_after = _classify(exc)
        return OperationResult.error(status, f"AWS Organizations: {operation} failed", code, retry_after)


def _classify(exc: ClientError | BotoCoreError) -> tuple[OperationStatus, str | None, float | None]:
    try:
        return classify_aws_error(exc)
    except ClientError as unclassified:
        error: Any = unclassified.response.get("Error", {})
        return OperationStatus.PERMANENT_ERROR, error.get("Code"), None


def organisations_role() -> str:
    """Return the tenant's organisations role, empty when no tenant or no role is configured."""
    tenant = get_aws_settings().tenant
    return tenant.org_role_arn if tenant is not None else ""


def build_aws_organizations_accounts(role_arn: str, *, max_groups: int, max_accounts: int) -> AwsOrganizationsAccounts:
    """Build the source; each read assumes ``role_arn`` through a fresh organizations client."""

    def client_factory() -> OrganizationsClient:
        return get_aws_client("organizations", role_arn=role_arn)

    return AwsOrganizationsAccounts(client_factory, max_groups=max_groups, max_accounts=max_accounts)
