"""Conformance tests for the cloud accounts implementations against the CloudAccounts Protocol.

The available pair is the AWS Organizations adapter, over a real boto3 client whose two listing
methods are replaced on the instance by pages read from a dictionary tree, and the in-memory fake
seeded with the same tree. The unavailable pair is the unconfigured implementation and the fake
with available=False. Assertions are on the Protocol's observable rules only. The enrolment tests
keep every production implementation in these fixtures and the fake under the fake-coverage rule.
"""

from collections.abc import Mapping
from typing import Any

import boto3
import pytest

from bin.check_fake_coverage import find_covered_protocols, find_fakes
from capabilities.cloud_accounts.adapters.aws_organizations import AwsOrganizationsAccounts
from capabilities.cloud_accounts.adapters.in_memory import InMemoryCloudAccounts
from capabilities.cloud_accounts.adapters.unconfigured import UnconfiguredCloudAccounts
from capabilities.cloud_accounts.api import CloudAccounts, MemberAccount
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from tests.fixtures.conformance import concrete_production_subclasses

pytestmark = pytest.mark.unit

ROOT = "ou-ab12-workload"
TEAM = "ou-ab12-teamunit"
SANDBOX = "ou-ab12-sandbox1"
CHILDREN: Mapping[str, tuple[str, ...]] = {ROOT: (TEAM, SANDBOX), TEAM: (), SANDBOX: ()}
MEMBERS: Mapping[str, tuple[MemberAccount, ...]] = {
    ROOT: (MemberAccount("100000000001", active=True),),
    TEAM: (MemberAccount("100000000002", active=True), MemberAccount("100000000003", active=False)),
    SANDBOX: (MemberAccount("100000000009", active=True),),
}


def _aws_adapter(monkeypatch: pytest.MonkeyPatch) -> AwsOrganizationsAccounts:
    client = boto3.client(
        "organizations", region_name="ca-central-1", aws_access_key_id="testing", aws_secret_access_key="testing"
    )

    def list_accounts_for_parent(**kwargs: Any) -> dict[str, Any]:
        accounts = MEMBERS[kwargs["ParentId"]]
        return {"Accounts": [{"Id": a.account_id, "State": "ACTIVE" if a.active else "SUSPENDED"} for a in accounts]}

    def list_organizational_units_for_parent(**kwargs: Any) -> dict[str, Any]:
        return {"OrganizationalUnits": [{"Id": child} for child in CHILDREN[kwargs["ParentId"]]]}

    monkeypatch.setattr(client, "list_accounts_for_parent", list_accounts_for_parent)
    monkeypatch.setattr(client, "list_organizational_units_for_parent", list_organizational_units_for_parent)
    return AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=10)


@pytest.fixture(params=["aws_organizations", "in_memory"])
def available(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> CloudAccounts:
    if request.param == "in_memory":
        return InMemoryCloudAccounts(children=CHILDREN, members=MEMBERS)
    return _aws_adapter(monkeypatch)


@pytest.fixture(params=["unconfigured", "in_memory"])
def unavailable(request: pytest.FixtureRequest) -> CloudAccounts:
    return UnconfiguredCloudAccounts() if request.param == "unconfigured" else InMemoryCloudAccounts(available=False)


def test_an_available_source_answers_the_active_accounts_of_the_included_subtree(available: CloudAccounts) -> None:
    result = available.active_accounts((ROOT,), ())

    assert available.is_available() is True
    assert (result.status, result.data) == (
        OperationStatus.SUCCESS,
        frozenset({"100000000001", "100000000002", "100000000009"}),
    )


def test_an_available_source_leaves_out_an_excluded_subtree(available: CloudAccounts) -> None:
    result = available.active_accounts((ROOT,), (SANDBOX,))

    assert result.data == frozenset({"100000000001", "100000000002"})


def test_an_unavailable_source_reports_it_on_every_read(unavailable: CloudAccounts) -> None:
    result = unavailable.active_accounts((ROOT,), ())

    assert unavailable.is_available() is False
    assert (result.status, result.error_code, result.data) == (
        OperationStatus.PERMANENT_ERROR,
        ErrorCode.CLOUD_ACCOUNTS_UNAVAILABLE,
        None,
    )


def test_the_fake_records_each_read() -> None:
    fake = InMemoryCloudAccounts(children=CHILDREN, members=MEMBERS)

    fake.active_accounts((ROOT,), (SANDBOX,))

    assert fake.reads == [((ROOT,), (SANDBOX,))]


def test_every_production_implementation_is_in_the_fixtures() -> None:
    assert concrete_production_subclasses(CloudAccounts) == {
        AwsOrganizationsAccounts,
        InMemoryCloudAccounts,
        UnconfiguredCloudAccounts,
    }


def test_the_fake_is_enrolled_in_the_fake_coverage_rule() -> None:
    assert "capabilities/cloud_accounts/api.py:CloudAccounts" in find_covered_protocols()
    assert "CloudAccounts" in find_fakes()
