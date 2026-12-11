"""Unit tests for choosing the process's cloud accounts implementation.

The AWS client factory is replaced where the adapter module looks it up, recording its arguments
and returning a real boto3 client with dummy credentials or refusing the role, so nothing reaches
AWS. The adapter builds its client only when it reads, so a role refusal is a classified result. The tenant's
organisations role is set through its environment variable, and the AWS settings and the provider
caches are cleared around each test, so each case observes only the role it sets.
"""

from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import boto3
import pytest
from botocore.exceptions import ClientError

from capabilities.cloud_accounts.adapters.aws_organizations import AwsOrganizationsAccounts
from capabilities.cloud_accounts.adapters.unconfigured import UnconfiguredCloudAccounts
from capabilities.cloud_accounts.api import get_cloud_accounts
from capabilities.cloud_accounts.providers import get_cloud_accounts_singleton
from contracts.operations.status import OperationStatus
from integrations.aws.settings import get_aws_settings
from tests.factories.aws import set_aws_tenant

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_caches() -> Iterator[None]:
    get_aws_settings.cache_clear()
    get_cloud_accounts_singleton.cache_clear()
    yield
    get_aws_settings.cache_clear()
    get_cloud_accounts_singleton.cache_clear()


def _recording(calls: list[dict[str, Any]]) -> Any:
    def get_aws_client(service_name: str, **kwargs: Any) -> Any:
        calls.append({"service_name": service_name, **kwargs})
        return boto3.client(
            "organizations", region_name="ca-central-1", aws_access_key_id="testing", aws_secret_access_key="testing"
        )

    return patch("capabilities.cloud_accounts.adapters.aws_organizations.get_aws_client", side_effect=get_aws_client)


def test_an_organisations_role_selects_the_aws_adapter_which_assumes_it_only_when_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    role = f"arn:aws:iam::{100000000000 + 7}:role/organisations-reader"
    set_aws_tenant(monkeypatch, org_role_arn=role)
    calls: list[dict[str, Any]] = []

    def refused(service_name: str, **kwargs: Any) -> Any:
        calls.append({"service_name": service_name, **kwargs})
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "not trusted"}}, "AssumeRole")

    with patch("capabilities.cloud_accounts.adapters.aws_organizations.get_aws_client", side_effect=refused):
        accounts = get_cloud_accounts()
        built_before_reading = list(calls)
        result = accounts.active_accounts(("ou-ab12-workload",), ())

    assert isinstance(accounts, AwsOrganizationsAccounts)
    assert built_before_reading == []
    assert [(call["service_name"], call["role_arn"]) for call in calls] == [("organizations", role)]
    assert (result.status, result.error_code) == (OperationStatus.UNAUTHORIZED, "AccessDenied")


def test_no_organisations_role_selects_the_unconfigured_source_and_builds_no_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_aws_tenant(monkeypatch, org_role_arn="")
    calls: list[dict[str, Any]] = []

    with _recording(calls):
        accounts = get_cloud_accounts()

    assert isinstance(accounts, UnconfiguredCloudAccounts)
    assert calls == []


def test_no_aws_tenant_at_all_selects_the_unconfigured_source(monkeypatch: pytest.MonkeyPatch) -> None:
    for field in ("INSTANCE_ID", "INSTANCE_ARN", "AUDIT_ROLE_ARN", "ORG_ROLE_ARN", "LOGGING_ROLE_ARN"):
        monkeypatch.delenv(f"AWS__TENANT__{field}", raising=False)
    calls: list[dict[str, Any]] = []

    with _recording(calls):
        accounts = get_cloud_accounts()

    assert isinstance(accounts, UnconfiguredCloudAccounts)
    assert calls == []


def test_the_provider_builds_one_source_per_process(monkeypatch: pytest.MonkeyPatch) -> None:
    set_aws_tenant(monkeypatch, org_role_arn="")

    assert get_cloud_accounts() is get_cloud_accounts()
