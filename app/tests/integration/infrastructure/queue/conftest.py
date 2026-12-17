"""Fixtures for the queue conformance suites: every QueueService implementation behind one harness.

The in-memory fake runs on a manual clock that the harness advances; the SQS adapter runs on
moto, where time passes for real, so its visibility and delay values are one second.
"""

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from contracts.queue import QueueService
from contracts.records import RecordStore
from infrastructure.queue.in_memory import InMemoryQueue
from infrastructure.queue.sqs import SqsQueueService
from infrastructure.records.in_memory import InMemoryRecordStore
from infrastructure.records.service import DynamoDBRecordStore

_REGION = "ca-central-1"
QUEUE_NAME = "conformance-work"
DLQ_NAME = "conformance-work-dlq"
OUTBOX_TABLE_NAME = "conformance_outbox"
MAX_RECEIVE_COUNT = 2
VISIBILITY_SECONDS = 1


@dataclass
class QueueHarness:
    """One implementation under test: its queue, its dead letters and a way to let time pass."""

    queue: QueueService
    dead_letter_bodies: Callable[[], list[str]]
    wait: Callable[[float], None]


class ManualClock:
    """A monotonic clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _set_moto_aws_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SECURITY_TOKEN", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", _REGION)
    monkeypatch.delenv("AWS_ENDPOINT_URL_SQS", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL_DYNAMODB", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)


def create_work_queues(client: Any) -> tuple[str, str]:
    """Create the work queue and its DLQ the way terraform/sqs.tf does; return their URLs."""
    dlq_url = client.create_queue(QueueName=DLQ_NAME)["QueueUrl"]
    dlq_arn = client.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    queue_url = client.create_queue(
        QueueName=QUEUE_NAME,
        Attributes={
            "VisibilityTimeout": str(VISIBILITY_SECONDS),
            "RedrivePolicy": f'{{"deadLetterTargetArn": "{dlq_arn}", "maxReceiveCount": "{MAX_RECEIVE_COUNT}"}}',
        },
    )["QueueUrl"]
    return queue_url, dlq_url


@pytest.fixture
def in_memory_queue_harness() -> QueueHarness:
    clock = ManualClock()
    queue = InMemoryQueue(visibility_timeout_seconds=VISIBILITY_SECONDS, max_receive_count=MAX_RECEIVE_COUNT, clock=clock)
    return QueueHarness(queue=queue, dead_letter_bodies=queue.dead_letter_bodies, wait=clock.advance)


@pytest.fixture
def sqs_queue_harness(monkeypatch: pytest.MonkeyPatch) -> Iterator[QueueHarness]:
    moto = pytest.importorskip("moto")
    boto3 = pytest.importorskip("boto3")
    _set_moto_aws_credentials(monkeypatch)

    with moto.mock_aws():
        client = boto3.client("sqs", region_name=_REGION)
        _, dlq_url = create_work_queues(client)

        def dead_letter_bodies() -> list[str]:
            received = client.receive_message(QueueUrl=dlq_url, MaxNumberOfMessages=10, WaitTimeSeconds=0)
            return [message["Body"] for message in received.get("Messages", [])]

        yield QueueHarness(
            queue=SqsQueueService(client, queue_name=QUEUE_NAME),
            dead_letter_bodies=dead_letter_bodies,
            wait=time.sleep,
        )


QUEUE_HARNESS_FIXTURES: dict[type[QueueService], str] = {
    InMemoryQueue: "in_memory_queue_harness",
    SqsQueueService: "sqs_queue_harness",
}


@pytest.fixture
def queue_service_implementations() -> frozenset[type[QueueService]]:
    """The implementations ``any_queue`` runs against, for the enrollment test."""
    return frozenset(QUEUE_HARNESS_FIXTURES)


@pytest.fixture(params=list(QUEUE_HARNESS_FIXTURES), ids=["in_memory", "sqs"])
def any_queue(request: pytest.FixtureRequest) -> QueueHarness:
    harness: QueueHarness = request.getfixturevalue(QUEUE_HARNESS_FIXTURES[request.param])
    return harness


def _create_outbox_table(client: Any) -> None:
    # The shape of sre_bot_outbox in terraform/dynamodb.tf.
    client.create_table(
        TableName=OUTBOX_TABLE_NAME,
        KeySchema=[{"AttributeName": "entry_id", "KeyType": "HASH"}],
        AttributeDefinitions=[
            {"AttributeName": "entry_id", "AttributeType": "S"},
            {"AttributeName": "pending", "AttributeType": "S"},
            {"AttributeName": "pending_since", "AttributeType": "N"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "by_pending",
                "KeySchema": [
                    {"AttributeName": "pending", "KeyType": "HASH"},
                    {"AttributeName": "pending_since", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
        BillingMode="PAY_PER_REQUEST",
    )


@pytest.fixture
def dynamodb_outbox_records(monkeypatch: pytest.MonkeyPatch) -> Iterator[DynamoDBRecordStore]:
    moto = pytest.importorskip("moto")
    boto3 = pytest.importorskip("boto3")
    _set_moto_aws_credentials(monkeypatch)

    with moto.mock_aws():
        client = boto3.client("dynamodb", region_name=_REGION)
        _create_outbox_table(client)
        yield DynamoDBRecordStore(dynamodb=client)


@pytest.fixture(params=["in_memory", "dynamodb"])
def outbox_records(request: pytest.FixtureRequest) -> RecordStore:
    """The outbox table on each record store."""
    if request.param == "in_memory":
        return InMemoryRecordStore()
    store: RecordStore = request.getfixturevalue("dynamodb_outbox_records")
    return store
