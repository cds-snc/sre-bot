"""Unit tests for the AWS Organizations adapter of the cloud accounts capability.

A real boto3 organizations client with dummy static credentials is wrapped in botocore's Stubber,
which checks each request against the service model and replays the queued responses in order:
for each group the walk reads, its accounts are listed, then its child organisational units.
The adapter takes a client factory and builds its client on each read, so the tests hand it the
stubbed client and, for a failed role assumption, a factory that raises. Assertions are on the
account set returned or on the classified failure; the adapter never raises for an SDK error, so a
refresh job can keep its last good read.
"""

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.stub import Stubber

from capabilities.cloud_accounts.adapters.aws_organizations import AwsOrganizationsAccounts
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from integrations.aws.settings import get_aws_settings

pytestmark = pytest.mark.unit

PARENT = "ou-ab12-parent01"
CHILD = "ou-ab12-child001"
SANDBOX = "ou-ab12-sandbox1"


def _account_id(n: int) -> str:
    return f"{100000000000 + n}"


@pytest.fixture(autouse=True)
def _fresh_aws_settings() -> Iterator[None]:
    get_aws_settings.cache_clear()
    yield
    get_aws_settings.cache_clear()


@pytest.fixture
def client() -> Any:
    return boto3.client("organizations", region_name="ca-central-1", aws_access_key_id="testing", aws_secret_access_key="testing")


def _accounts(
    stub: Stubber, parent: str, page: list[tuple[int, str]], next_token: str | None = None, *, token: str | None = None
) -> None:
    response: dict[str, Any] = {"Accounts": [{"Id": _account_id(n), "State": state} for n, state in page]}
    if next_token:
        response["NextToken"] = next_token
    params: dict[str, Any] = {"ParentId": parent}
    if token:
        params["NextToken"] = token
    stub.add_response("list_accounts_for_parent", response, params)


def _children(stub: Stubber, parent: str, children: list[str]) -> None:
    stub.add_response(
        "list_organizational_units_for_parent",
        {"OrganizationalUnits": [{"Id": child} for child in children]},
        {"ParentId": parent},
    )


def test_the_adapter_reads_every_page_of_a_group_and_its_child_units(client: Any) -> None:
    adapter = AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=10)
    with Stubber(client) as stub:
        _accounts(stub, PARENT, [(1, "ACTIVE"), (2, "SUSPENDED")], next_token="page-2")
        _accounts(stub, PARENT, [(3, "ACTIVE")], token="page-2")
        _children(stub, PARENT, [CHILD])
        _accounts(stub, CHILD, [(4, "ACTIVE"), (5, "PENDING_CLOSURE")])
        _children(stub, CHILD, [])

        result = adapter.active_accounts((PARENT,), ())

        stub.assert_no_pending_responses()
    assert adapter.is_available() is True
    assert (result.status, result.data) == (
        OperationStatus.SUCCESS,
        frozenset({_account_id(1), _account_id(3), _account_id(4)}),
    )


def test_an_excluded_unit_is_never_read(client: Any) -> None:
    adapter = AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=10)
    with Stubber(client) as stub:
        _accounts(stub, PARENT, [(1, "ACTIVE")])
        _children(stub, PARENT, [SANDBOX])

        result = adapter.active_accounts((PARENT,), (SANDBOX,))

        stub.assert_no_pending_responses()
    assert result.data == frozenset({_account_id(1)})


def test_a_denied_listing_is_an_unauthorized_result(client: Any) -> None:
    adapter = AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=10)
    with Stubber(client) as stub:
        stub.add_client_error("list_accounts_for_parent", service_error_code="AccessDeniedException", http_status_code=403)

        result = adapter.active_accounts((PARENT,), ())

    assert (result.status, result.error_code, result.data) == (OperationStatus.UNAUTHORIZED, "AccessDeniedException", None)


def test_a_throttled_listing_is_a_transient_result(client: Any) -> None:
    adapter = AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=10)
    with Stubber(client) as stub:
        _accounts(stub, PARENT, [(1, "ACTIVE")])
        stub.add_client_error(
            "list_organizational_units_for_parent", service_error_code="TooManyRequestsException", http_status_code=429
        )

        result = adapter.active_accounts((PARENT,), ())

    assert (result.status, result.error_code, result.retry_after) == (
        OperationStatus.TRANSIENT_ERROR,
        "TooManyRequestsException",
        get_aws_settings().transient_retry_after_seconds,
    )


def test_an_unclassified_service_error_is_a_permanent_result(client: Any) -> None:
    adapter = AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=10)
    with Stubber(client) as stub:
        stub.add_client_error("list_accounts_for_parent", service_error_code="ParentNotFoundException", http_status_code=400)

        result = adapter.active_accounts((PARENT,), ())

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, "ParentNotFoundException")


def test_a_network_failure_is_a_transient_result(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def unreachable(**kwargs: Any) -> Any:
        raise EndpointConnectionError(endpoint_url="https://organizations.example")

    monkeypatch.setattr(client, "list_accounts_for_parent", unreachable)
    adapter = AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=10)

    result = adapter.active_accounts((PARENT,), ())

    assert (result.status, result.error_code) == (OperationStatus.TRANSIENT_ERROR, "EndpointConnectionError")


def test_a_read_past_the_account_bound_fails_whole(client: Any) -> None:
    adapter = AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=1)
    with Stubber(client) as stub:
        _accounts(stub, PARENT, [(1, "ACTIVE"), (2, "ACTIVE")])

        result = adapter.active_accounts((PARENT,), ())

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.CLOUD_ACCOUNTS_LIMIT_EXCEEDED)


def test_the_account_bound_stops_the_listing_before_the_next_page(client: Any) -> None:
    adapter = AwsOrganizationsAccounts(lambda: client, max_groups=10, max_accounts=1)
    with Stubber(client) as stub:
        _accounts(stub, PARENT, [(1, "ACTIVE"), (2, "ACTIVE")], next_token="page-2")

        result = adapter.active_accounts((PARENT,), ())

        stub.assert_no_pending_responses()
    assert result.error_code == ErrorCode.CLOUD_ACCOUNTS_LIMIT_EXCEEDED


def test_a_refused_role_assumption_is_an_unauthorized_result() -> None:
    def refused() -> Any:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "not trusted"}}, "AssumeRole")

    result = AwsOrganizationsAccounts(refused, max_groups=10, max_accounts=10).active_accounts((PARENT,), ())

    assert (result.status, result.error_code, result.data) == (OperationStatus.UNAUTHORIZED, "AccessDenied", None)


def test_each_read_builds_its_own_client(client: Any) -> None:
    built: list[Any] = []

    def factory() -> Any:
        built.append(client)
        return client

    adapter = AwsOrganizationsAccounts(factory, max_groups=10, max_accounts=10)
    with Stubber(client) as stub:
        for _ in range(2):
            _accounts(stub, PARENT, [(1, "ACTIVE")])
            _children(stub, PARENT, [])
        adapter.active_accounts((PARENT,), ())
        adapter.active_accounts((PARENT,), ())

    assert len(built) == 2
