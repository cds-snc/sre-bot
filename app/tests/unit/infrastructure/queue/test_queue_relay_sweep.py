"""The outbox relay's sweep: entries the flush missed are sent after a minimum age; stale ones are reported once.

The outbox runs on the in-memory record store and queue with a manual clock. A queue stub
that refuses every send stands for an SQS outage, so an entry stays pending long enough to
become stale. Assertions read the queue, the outbox's pending list and the captured log.
"""

from datetime import UTC, datetime, timedelta

from structlog.testing import capture_logs

from contracts.operations import OperationResult
from contracts.queue import Outbox, QueueMessage, parse_message
from infrastructure.queue.in_memory import InMemoryQueue
from infrastructure.queue.relay import sweep
from infrastructure.records.in_memory import InMemoryRecordStore

_START = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)


class _Clock:
    def __init__(self) -> None:
        self.now = _START

    def __call__(self) -> datetime:
        return self.now


class _DownQueue(InMemoryQueue):
    def send(self, message: QueueMessage, *, delay_seconds: int = 0) -> OperationResult[None]:  # type: ignore[override]
        return OperationResult.transient_error("sqs unavailable")


def _message() -> QueueMessage:
    return QueueMessage(
        id="declare_later_part:inc-1",
        source="incident.response",
        type="incident.declare.later_part.v1",
        subject="incident:inc-1",
        time=_START,
    )


def _committed_outbox(queue: InMemoryQueue, clock: _Clock) -> Outbox:
    records = InMemoryRecordStore()
    outbox = Outbox(records, queue, table_name="outbox", sent_ttl_seconds=3600, clock=clock)
    assert records.write_atomically([outbox.entry(_message())]).is_success
    return outbox


def _sweep(outbox: Outbox) -> int:
    return sweep(outbox, min_age_seconds=10, stale_seconds=120, batch_size=25)


def test_an_entry_younger_than_the_minimum_age_is_left_to_the_flush():
    queue, clock = InMemoryQueue(), _Clock()
    outbox = _committed_outbox(queue, clock)
    clock.now = _START + timedelta(seconds=5)

    assert _sweep(outbox) == 0
    assert queue.receive(max_messages=10, wait_seconds=0).data == ()


def test_an_entry_missed_by_the_flush_is_sent_after_the_minimum_age():
    queue, clock = InMemoryQueue(), _Clock()
    outbox = _committed_outbox(queue, clock)
    clock.now = _START + timedelta(seconds=11)

    assert _sweep(outbox) == 1
    received = queue.receive(max_messages=10, wait_seconds=0).data or ()
    assert [parse_message(message.body) for message in received] == [_message()]
    assert outbox.pending(older_than_seconds=0, limit=10).data == ()


def test_a_stale_entry_logs_outbox_entry_stale_once():
    clock = _Clock()
    outbox = _committed_outbox(_DownQueue(), clock)

    with capture_logs() as captured:
        clock.now = _START + timedelta(seconds=60)
        _sweep(outbox)
        clock.now = _START + timedelta(seconds=130)
        _sweep(outbox)
        clock.now = _START + timedelta(seconds=160)
        _sweep(outbox)

    stale = [event for event in captured if event["event"] == "outbox_entry_stale"]
    assert len(stale) == 1
    assert stale[0]["log_level"] == "error"
    assert stale[0]["entry_id"] == "declare_later_part:inc-1"
    assert stale[0]["message_type"] == "incident.declare.later_part.v1"
    assert stale[0]["age_seconds"] == 130
    assert len(outbox.pending(older_than_seconds=0, limit=10).data or ()) == 1
