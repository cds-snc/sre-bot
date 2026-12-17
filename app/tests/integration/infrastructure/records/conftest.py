"""Fixtures for the records store conformance suites.

The ``record_store`` fixture yields the moto-backed DynamoDB store; the
``any_record_store`` fixture is parametrized over ``RECORD_STORE_FIXTURES``
(the in-memory fake and the moto-backed store) so one suite runs identical
cases against both; the enrollment test checks that mapping lists every
concrete RecordStore implementation.
"""

from collections.abc import Iterator
from typing import Any

import pytest

from contracts.records import KeySchema, RecordIndex, RecordStore, RecordTable
from infrastructure.records.in_memory import InMemoryRecordStore
from infrastructure.records.service import DynamoDBRecordStore
from integrations.aws import client as aws_client

_REGION = "ca-central-1"

RECORDS_TEST_TABLE = RecordTable(
    name="test-sre-bot-record-store",
    key=KeySchema(partition="pk", sort="sk"),
    indexes={
        "by_user": RecordIndex(
            physical_name="user-timestamp-index",
            key=KeySchema(partition="user", sort="timestamp"),
        ),
    },
)

# A second table with a partition-only key, for writes that span tables.
RECORDS_CLAIMS_TABLE = RecordTable(name="test-sre-bot-record-claims", key=KeySchema(partition="claim"))


def _set_moto_aws_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set dummy AWS credentials so moto never touches real AWS."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", _REGION)
    monkeypatch.delenv("AWS_ENDPOINT_URL_DYNAMODB", raising=False)
    aws_client.get_aws_settings.cache_clear()


def _create_records_table(client: Any) -> None:
    index = RECORDS_TEST_TABLE.indexes["by_user"]
    client.create_table(
        TableName=RECORDS_TEST_TABLE.name,
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
            {"AttributeName": "user", "AttributeType": "S"},
            {"AttributeName": "timestamp", "AttributeType": "S"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": index.physical_name,
                "KeySchema": [
                    {"AttributeName": "user", "KeyType": "HASH"},
                    {"AttributeName": "timestamp", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
        BillingMode="PAY_PER_REQUEST",
    )


@pytest.fixture
def record_store(monkeypatch: pytest.MonkeyPatch) -> Iterator[DynamoDBRecordStore]:
    moto = pytest.importorskip("moto")
    boto3 = pytest.importorskip("boto3")
    _set_moto_aws_credentials(monkeypatch)

    with moto.mock_aws():
        client = boto3.client("dynamodb", region_name=_REGION)
        _create_records_table(client)
        client.create_table(
            TableName=RECORDS_CLAIMS_TABLE.name,
            KeySchema=[{"AttributeName": "claim", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "claim", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield DynamoDBRecordStore(dynamodb=client)


RECORD_STORE_FIXTURES: dict[type[RecordStore], str] = {
    InMemoryRecordStore: "in_memory_record_store",
    DynamoDBRecordStore: "record_store",
}


@pytest.fixture
def in_memory_record_store() -> InMemoryRecordStore:
    return InMemoryRecordStore()


@pytest.fixture
def record_store_implementations() -> frozenset[type[RecordStore]]:
    """The implementations ``any_record_store`` runs against, for the enrollment test."""
    return frozenset(RECORD_STORE_FIXTURES)


@pytest.fixture(params=list(RECORD_STORE_FIXTURES), ids=["in_memory", "dynamodb"])
def any_record_store(request: pytest.FixtureRequest) -> RecordStore:
    store: RecordStore = request.getfixturevalue(RECORD_STORE_FIXTURES[request.param])
    return store
