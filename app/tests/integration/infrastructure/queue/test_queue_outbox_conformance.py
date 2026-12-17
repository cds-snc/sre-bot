"""The outbox over the records contract, on the in-memory and the DynamoDB record store.

A producer adds the entry to its own atomic write; the outbox lists pending entries oldest
first, sends them and clears them with a guard. Each case runs on both record stores (the
DynamoDB one on moto with the terraform table shape) and on the in-memory queue fake, and
asserts through the records and the queue, never through the store's internals.
"""

from datetime import UTC, datetime, timedelta

from contracts.queue import Outbox, QueueMessage, parse_message
from contracts.records import ConflictReason, MustNotExist, PutRecord, RecordStore
from infrastructure.queue.in_memory import InMemoryQueue
from tests.integration.infrastructure.queue.conftest import OUTBOX_TABLE_NAME

_START = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)
_SENT_TTL = 7 * 24 * 3600


class _Clock:
    def __init__(self) -> None:
        self.now = _START

    def __call__(self) -> datetime:
        return self.now


def _message(subject_id: str) -> QueueMessage:
    return QueueMessage(
        id=f"declare_later_part:{subject_id}",
        source="incident.response",
        type="incident.declare.later_part.v1",
        subject=f"incident:{subject_id}",
        time=_START,
    )


def _outbox(records: RecordStore, queue: InMemoryQueue, clock: _Clock) -> Outbox:
    return Outbox(records, queue, table_name=OUTBOX_TABLE_NAME, sent_ttl_seconds=_SENT_TTL, clock=clock)


def _commit(records: RecordStore, write: PutRecord) -> None:
    result = records.write_atomically([write])
    assert result.is_success and result.data is not None and result.data.committed


def test_entry_is_a_must_not_exist_put_keyed_by_the_message_id(outbox_records: RecordStore):
    outbox = _outbox(outbox_records, InMemoryQueue(), _Clock())

    write = outbox.entry(_message("inc-1"))

    assert isinstance(write.condition, MustNotExist)
    assert write.table.name == OUTBOX_TABLE_NAME
    assert write.item["entry_id"] == "declare_later_part:inc-1"
    assert write.item["pending_since"] == int(_START.timestamp())
    assert parse_message(write.item["message"]) == _message("inc-1")


def test_a_second_entry_with_the_same_id_is_a_conflict(outbox_records: RecordStore):
    outbox = _outbox(outbox_records, InMemoryQueue(), _Clock())
    _commit(outbox_records, outbox.entry(_message("inc-1")))

    result = outbox_records.write_atomically([outbox.entry(_message("inc-1"))])

    assert result.is_success and result.data is not None
    assert result.data.conflict is not None
    assert result.data.conflict.reason is ConflictReason.EXISTS


def test_pending_lists_entries_older_than_the_minimum_age_oldest_first(outbox_records: RecordStore):
    clock = _Clock()
    outbox = _outbox(outbox_records, InMemoryQueue(), clock)
    for minutes, subject in ((0, "inc-old"), (1, "inc-mid"), (2, "inc-new")):
        clock.now = _START + timedelta(minutes=minutes)
        _commit(outbox_records, outbox.entry(_message(subject)))
    clock.now = _START + timedelta(minutes=2, seconds=5)

    pending = outbox.pending(older_than_seconds=10, limit=10)

    assert pending.is_success
    assert [entry.message.subject for entry in pending.data or ()] == ["incident:inc-old", "incident:inc-mid"]


def test_flush_sends_the_committed_entry_and_clears_it(outbox_records: RecordStore):
    queue = InMemoryQueue()
    clock = _Clock()
    outbox = _outbox(outbox_records, queue, clock)
    write = outbox.entry(_message("inc-1"))
    _commit(outbox_records, write)

    outbox.flush([write])

    received = queue.receive(max_messages=10, wait_seconds=0).data or ()
    assert [parse_message(message.body) for message in received] == [_message("inc-1")]
    clock.now = _START + timedelta(hours=1)
    assert outbox.pending(older_than_seconds=0, limit=10).data == ()
    stored = outbox_records.get(write.table, {"entry_id": "declare_later_part:inc-1"}).data
    assert stored["expires_at"] == int(_START.timestamp()) + _SENT_TTL
    assert "pending" not in stored and "pending_since" not in stored


def test_flush_of_an_uncommitted_entry_sends_nothing(outbox_records: RecordStore):
    queue = InMemoryQueue()
    outbox = _outbox(outbox_records, queue, _Clock())

    outbox.flush([outbox.entry(_message("inc-1"))])

    assert queue.receive(max_messages=10, wait_seconds=0).data == ()


def test_a_guarded_clear_by_a_second_sender_reports_a_conflict(outbox_records: RecordStore):
    clock = _Clock()
    first = _outbox(outbox_records, InMemoryQueue(), clock)
    second = _outbox(outbox_records, InMemoryQueue(), clock)
    _commit(outbox_records, first.entry(_message("inc-1")))
    clock.now = _START + timedelta(minutes=1)
    (seen_by_first,) = first.pending(older_than_seconds=0, limit=10).data or ()
    (seen_by_second,) = second.pending(older_than_seconds=0, limit=10).data or ()

    assert first.mark_sent(seen_by_first).data is True
    assert second.mark_sent(seen_by_second).data is False


def test_a_stale_entry_is_reported_once(outbox_records: RecordStore):
    clock = _Clock()
    outbox = _outbox(outbox_records, InMemoryQueue(), clock)
    _commit(outbox_records, outbox.entry(_message("inc-1")))
    clock.now = _START + timedelta(minutes=5)
    (entry,) = outbox.pending(older_than_seconds=0, limit=10).data or ()

    assert outbox.report_stale(entry).data is True
    (again,) = outbox.pending(older_than_seconds=0, limit=10).data or ()
    assert outbox.report_stale(again).data is False
