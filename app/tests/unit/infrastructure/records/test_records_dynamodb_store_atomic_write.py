"""DynamoDBRecordStore.write_atomically: the request it sends and how it reads a cancellation.

A real boto3 DynamoDB client built with static dummy credentials is wrapped in
botocore.stub.Stubber, which validates each request and modeled error against
the service model and asserts the exact parameters the store builds. The request token botocore adds after
that check is read from the serialized request in a moto-backed case.
Cancellations are modeled as ``TransactionCanceledException`` with
per-item reasons in request order.
"""

import json
from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.stub import Stubber

from contracts.operations.status import OperationStatus
from contracts.records import (
    AtomicWriteResult,
    ConflictReason,
    Expected,
    KeySchema,
    MustNotExist,
    PutRecord,
    RecordTable,
    SetAttribute,
    UpdateRecord,
    WriteConflict,
)
from infrastructure.records.service import DynamoDBRecordStore

pytestmark = pytest.mark.unit

TABLE = RecordTable(name="things", key=KeySchema(partition="pk", sort="sk"))
CLAIMS = RecordTable(name="claims", key=KeySchema(partition="claim"))

WRITES = [
    PutRecord(CLAIMS, {"claim": "c1", "person": "p1"}, MustNotExist()),
    UpdateRecord(TABLE, {"pk": "p1", "sk": "profile"}, [SetAttribute("status", "linked")], expected={"status": "new"}),
    PutRecord(TABLE, {"pk": "p2", "sk": "profile", "version": 2}, Expected({"version": 1})),
]


@pytest.fixture
def client() -> Any:
    return boto3.client("dynamodb", region_name="ca-central-1", aws_access_key_id="testing", aws_secret_access_key="testing")


@pytest.fixture
def stubber(client: Any) -> Iterator[Stubber]:
    with Stubber(client) as stub:
        yield stub
        stub.assert_no_pending_responses()


@pytest.fixture
def store(client: Any) -> DynamoDBRecordStore:
    return DynamoDBRecordStore(dynamodb=client)


def _expected_request() -> dict[str, Any]:
    return {
        "TransactItems": [
            {
                "Put": {
                    "TableName": "claims",
                    "Item": {"claim": {"S": "c1"}, "person": {"S": "p1"}},
                    "ConditionExpression": "attribute_not_exists(#pk)",
                    "ExpressionAttributeNames": {"#pk": "claim"},
                    "ReturnValuesOnConditionCheckFailure": "ALL_OLD",
                }
            },
            {
                "Update": {
                    "TableName": "things",
                    "Key": {"pk": {"S": "p1"}, "sk": {"S": "profile"}},
                    "UpdateExpression": "SET #c0 = :v0",
                    "ConditionExpression": "attribute_exists(#pk) AND #e0 = :e0",
                    "ExpressionAttributeNames": {"#pk": "pk", "#c0": "status", "#e0": "status"},
                    "ExpressionAttributeValues": {":v0": {"S": "linked"}, ":e0": {"S": "new"}},
                    "ReturnValuesOnConditionCheckFailure": "ALL_OLD",
                }
            },
            {
                "Put": {
                    "TableName": "things",
                    "Item": {"pk": {"S": "p2"}, "sk": {"S": "profile"}, "version": {"N": "2"}},
                    "ConditionExpression": "#e0 = :e0",
                    "ExpressionAttributeNames": {"#e0": "version"},
                    "ExpressionAttributeValues": {":e0": {"N": "1"}},
                    "ReturnValuesOnConditionCheckFailure": "ALL_OLD",
                }
            },
        ]
    }


def _cancel(stubber: Stubber, reasons: list[dict[str, Any]]) -> None:
    stubber.add_client_error(
        "transact_write_items",
        service_error_code="TransactionCanceledException",
        service_message="Transaction cancelled",
        modeled_fields={"CancellationReasons": reasons},
        expected_params=_expected_request(),
    )


def test_one_transaction_carries_every_write(stubber: Stubber, store: DynamoDBRecordStore) -> None:
    stubber.add_response("transact_write_items", {}, _expected_request())

    result = store.write_atomically(WRITES)

    assert result.is_success
    assert result.data == AtomicWriteResult()


@pytest.mark.parametrize(
    ("reasons", "conflict"),
    [
        (
            [{"Code": "ConditionalCheckFailed", "Item": {"claim": {"S": "c1"}}}, {"Code": "None"}, {"Code": "None"}],
            WriteConflict(0, ConflictReason.EXISTS),
        ),
        ([{"Code": "None"}, {"Code": "ConditionalCheckFailed"}, {"Code": "None"}], WriteConflict(1, ConflictReason.MISSING)),
        (
            [{"Code": "None"}, {"Code": "ConditionalCheckFailed", "Item": {"pk": {"S": "p1"}}}, {"Code": "None"}],
            WriteConflict(1, ConflictReason.GUARD),
        ),
        ([{"Code": "None"}, {"Code": "None"}, {"Code": "ConditionalCheckFailed"}], WriteConflict(2, ConflictReason.GUARD)),
        (
            [{"Code": "None"}, {"Code": "TransactionConflict"}, {"Code": "ConditionalCheckFailed"}],
            WriteConflict(2, ConflictReason.GUARD),
        ),
    ],
    ids=["put-exists", "update-missing", "update-guard", "put-guard", "condition-beats-concurrency"],
)
def test_a_failed_condition_is_a_conflict(
    stubber: Stubber, store: DynamoDBRecordStore, reasons: list[dict[str, Any]], conflict: WriteConflict
) -> None:
    _cancel(stubber, reasons)

    result = store.write_atomically(WRITES)

    assert result.is_success
    assert result.data == AtomicWriteResult(conflict)


@pytest.mark.parametrize("code", ["TransactionConflict", "ThrottlingError", "ProvisionedThroughputExceeded"])
def test_a_cancellation_without_a_failed_condition_is_transient(stubber: Stubber, store: DynamoDBRecordStore, code: str) -> None:
    _cancel(stubber, [{"Code": "None"}, {"Code": code}, {"Code": "None"}])

    result = store.write_atomically(WRITES)

    assert result.status is OperationStatus.TRANSIENT_ERROR


def test_a_validation_cancellation_is_permanent(stubber: Stubber, store: DynamoDBRecordStore) -> None:
    _cancel(stubber, [{"Code": "None"}, {"Code": "ValidationError"}, {"Code": "None"}])

    result = store.write_atomically(WRITES)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == "ValidationError"


def test_a_request_still_in_flight_is_transient(stubber: Stubber, store: DynamoDBRecordStore) -> None:
    stubber.add_client_error(
        "transact_write_items",
        service_error_code="TransactionInProgressException",
        expected_params=_expected_request(),
    )

    result = store.write_atomically(WRITES)

    assert result.status is OperationStatus.TRANSIENT_ERROR


def test_the_sdk_sends_one_request_token_per_call(monkeypatch: pytest.MonkeyPatch) -> None:
    moto = pytest.importorskip("moto")
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.delenv("AWS_ENDPOINT_URL_DYNAMODB", raising=False)
    with moto.mock_aws():
        client = boto3.client("dynamodb", region_name="ca-central-1")
        client.create_table(
            TableName="claims",
            KeySchema=[{"AttributeName": "claim", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "claim", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        tokens: list[str] = []
        client.meta.events.register(
            "request-created.dynamodb.TransactWriteItems",
            lambda request, **_: tokens.append(json.loads(request.body)["ClientRequestToken"]),
        )
        store = DynamoDBRecordStore(dynamodb=client)

        assert store.write_atomically([PutRecord(CLAIMS, {"claim": "c1"}, MustNotExist())]).is_success
        assert store.write_atomically([PutRecord(CLAIMS, {"claim": "c2"}, MustNotExist())]).is_success

    assert len(tokens) == 2
    assert all(1 <= len(token) <= 36 for token in tokens)
    assert tokens[0] != tokens[1]
