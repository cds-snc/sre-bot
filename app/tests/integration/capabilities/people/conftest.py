"""Fixtures for the people store's contract tests: the store over each records store implementation.

The in-memory records store is the fake consumers use; the DynamoDB records store runs against
moto with the people table created as terraform declares it (``pk`` and ``sk`` strings, the keys-only
``by_email_key`` index), so one
suite proves both behave alike, conditional and atomic writes included.
"""

from collections.abc import Iterator
from dataclasses import dataclass

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.people.domain import EmailKeyer
from capabilities.people.settings import PeopleSettings
from capabilities.people.store.items import people_table
from capabilities.people.store.people import RecordPeople
from contracts.records import RecordStore, RecordTable
from infrastructure.records.in_memory import InMemoryRecordStore
from infrastructure.records.service import DynamoDBRecordStore
from integrations.aws import client as aws_client

KEYER = EmailKeyer.from_secret("a-test-email-key-secret-of-32-chars!")

_REGION = "ca-central-1"
TABLE = people_table(PeopleSettings.model_fields["table_name"].default)


@dataclass
class PeopleHarness:
    """The store under test with the records store and audit trail it writes to."""

    people: RecordPeople
    records: RecordStore
    table: RecordTable
    audit: InMemoryAuditTrail

    def items(self) -> list[dict[str, object]]:
        """Every item in the people table."""
        read = self.records.read_all(self.table, max_items=1000)
        assert read.is_success
        return list(read.data or [])


def _harness(records: RecordStore, *, max_merge_hops: int = 5) -> PeopleHarness:
    audit = InMemoryAuditTrail()
    return PeopleHarness(RecordPeople(records, TABLE, audit, max_merge_hops=max_merge_hops, keyer=KEYER), records, TABLE, audit)


@pytest.fixture
def dynamodb_records(monkeypatch: pytest.MonkeyPatch) -> Iterator[DynamoDBRecordStore]:
    moto = pytest.importorskip("moto")
    boto3 = pytest.importorskip("boto3")
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SECURITY_TOKEN", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", _REGION)
    monkeypatch.delenv("AWS_ENDPOINT_URL_DYNAMODB", raising=False)
    aws_client.get_aws_settings.cache_clear()
    with moto.mock_aws():
        client = boto3.client("dynamodb", region_name=_REGION)
        client.create_table(
            TableName=TABLE.name,
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
                {"AttributeName": "email_key", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "by_email_key",
                    "KeySchema": [{"AttributeName": "email_key", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "KEYS_ONLY"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        yield DynamoDBRecordStore(dynamodb=client)
    aws_client.get_aws_settings.cache_clear()


@pytest.fixture(params=["in_memory", "dynamodb"])
def records(request: pytest.FixtureRequest) -> RecordStore:
    if request.param == "in_memory":
        return InMemoryRecordStore()
    store: RecordStore = request.getfixturevalue("dynamodb_records")
    return store


@pytest.fixture
def harness(records: RecordStore) -> PeopleHarness:
    return _harness(records)


@pytest.fixture
def short_chain(records: RecordStore) -> PeopleHarness:
    """A store that follows at most one merged-into tombstone."""
    return _harness(records, max_merge_hops=1)
