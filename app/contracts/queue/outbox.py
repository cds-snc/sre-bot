"""The transactional outbox: a message is recorded with the change that causes it, then relayed.

A producer adds ``Outbox.entry(message)`` to its own ``write_atomically`` batch, so the
message exists exactly when the change does; after the commit it calls ``flush`` with the
same writes, and the relay's sweeper sends whatever the flush missed (decisions/reliability.md,
Outbox). An entry is pending while it carries ``pending`` and ``pending_since`` (the sparse
``by_pending`` index); sending clears both under a guard and sets ``expires_at``, so a sent
entry is kept a while for inspection and then expires. Two senders racing send twice: the
consumer's claim absorbs the duplicate.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, final

import structlog

from contracts.operations import OperationResult, OperationStatus
from contracts.queue.message import MessageParseError, QueueMessage, encode_message, parse_message
from contracts.queue.service import QueueService
from contracts.records import (
    KeySchema,
    MustNotExist,
    PutRecord,
    RecordIndex,
    RecordQuery,
    RecordStore,
    RecordTable,
    RemoveAttribute,
    SetAttribute,
    SortCondition,
    SortOperator,
)

logger = structlog.get_logger()

# Attribute and index names; they match sre_bot_outbox in terraform/dynamodb.tf.
ENTRY_ID = "entry_id"
MESSAGE = "message"
PENDING = "pending"
PENDING_SINCE = "pending_since"
PENDING_VALUE = "pending"
SENT_AT = "sent_at"
EXPIRES_AT = "expires_at"
STALE_REPORTED_AT = "stale_reported_at"
BY_PENDING = "by_pending"


def outbox_table(name: str) -> RecordTable:
    """The outbox table: keyed by entry id, with the sparse ``by_pending`` index."""
    return RecordTable(
        name=name,
        key=KeySchema(partition=ENTRY_ID),
        indexes={BY_PENDING: RecordIndex(physical_name=BY_PENDING, key=KeySchema(partition=PENDING, sort=PENDING_SINCE))},
    )


@dataclass(frozen=True, slots=True)
class OutboxEntry:
    """A pending entry as read back: its message and when it became pending (epoch seconds)."""

    message: QueueMessage
    pending_since: int


@final
class Outbox:
    """Record, list, send and clear outbox entries over the records contract and one queue."""

    def __init__(
        self,
        records: RecordStore,
        queue: QueueService,
        *,
        table_name: str,
        sent_ttl_seconds: int,
        clock: Callable[[], datetime],
    ) -> None:
        self._records = records
        self._queue = queue
        self._table = outbox_table(table_name)
        self._sent_ttl_seconds = sent_ttl_seconds
        self._clock = clock

    def entry(self, message: QueueMessage) -> PutRecord:
        """The write that records ``message`` as pending; it conflicts when the id already exists."""
        item = {
            ENTRY_ID: message.id,
            MESSAGE: encode_message(message),
            PENDING: PENDING_VALUE,
            PENDING_SINCE: self._now(),
        }
        return PutRecord(table=self._table, item=item, condition=MustNotExist())

    def flush(self, writes: Iterable[PutRecord]) -> None:
        """Send the committed entries among ``writes`` now, best effort; the sweeper retries the rest."""
        for write in writes:
            try:
                entry = OutboxEntry(message=parse_message(write.item[MESSAGE]), pending_since=write.item[PENDING_SINCE])
            except (KeyError, MessageParseError) as exc:
                logger.warning("outbox_flush_skipped", reason=str(exc))
                continue
            if self._is_pending(entry):
                self.send(entry)

    def pending(self, *, older_than_seconds: int, limit: int) -> OperationResult[tuple[OutboxEntry, ...]]:
        """Pending entries that became pending more than ``older_than_seconds`` ago, oldest first."""
        query = RecordQuery(
            partition=PENDING_VALUE,
            index=BY_PENDING,
            sort=SortCondition(SortOperator.LT, self._now() - older_than_seconds),
            limit=limit,
        )
        result = self._records.query(self._table, query)
        if not result.is_success:
            return OperationResult.error(result.status, result.message or "outbox query failed", result.error_code)
        entries: list[OutboxEntry] = []
        for item in result.data or ():
            try:
                entries.append(OutboxEntry(message=parse_message(item[MESSAGE]), pending_since=int(item[PENDING_SINCE])))
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning("outbox_entry_unreadable", entry_id=item.get(ENTRY_ID), reason=str(exc))
        return OperationResult.success(data=tuple(entries))

    def send(self, entry: OutboxEntry) -> OperationResult[bool]:
        """Send the entry's message, then clear it; the data is False when another sender cleared it first."""
        sent = self._queue.send(entry.message)
        if not sent.is_success:
            logger.warning("outbox_send_failed", entry_id=entry.message.id, reason=sent.message)
            return OperationResult.error(sent.status, sent.message or "queue send failed", sent.error_code)
        return self.mark_sent(entry)

    def mark_sent(self, entry: OutboxEntry) -> OperationResult[bool]:
        """Clear a pending entry; the data is False when its ``pending_since`` no longer matches."""
        now = self._now()
        changes = [
            RemoveAttribute(PENDING),
            RemoveAttribute(PENDING_SINCE),
            SetAttribute(SENT_AT, now),
            SetAttribute(EXPIRES_AT, now + self._sent_ttl_seconds),
        ]
        return self._guarded(entry, changes, "outbox_mark_sent", stale_guard=False)

    def report_stale(self, entry: OutboxEntry) -> OperationResult[bool]:
        """Mark a pending entry as reported stale; the data is True only for the first report."""
        return self._guarded(entry, [SetAttribute(STALE_REPORTED_AT, self._now())], "outbox_report_stale", stale_guard=True)

    def _guarded(self, entry: OutboxEntry, changes: list[Any], operation: str, *, stale_guard: bool) -> OperationResult[bool]:
        expected: dict[str, int | str | None] = {PENDING: PENDING_VALUE, PENDING_SINCE: entry.pending_since}
        if stale_guard:
            expected[STALE_REPORTED_AT] = None
        result = self._records.update(self._table, {ENTRY_ID: entry.message.id}, changes, expected=expected)
        if result.is_success:
            return OperationResult.success(data=result.data is not None)
        if result.error_code is None and result.status is OperationStatus.NOT_FOUND:
            return OperationResult.success(data=False)
        return OperationResult.error(result.status, result.message or f"{operation} failed", result.error_code)

    def age_seconds(self, entry: OutboxEntry) -> int:
        """How long the entry has been pending, by this outbox's clock."""
        return self._now() - entry.pending_since

    def _is_pending(self, entry: OutboxEntry) -> bool:
        stored = self._records.get(self._table, {ENTRY_ID: entry.message.id})
        if not stored.is_success or not isinstance(stored.data, Mapping):
            return False
        return stored.data.get(PENDING) == PENDING_VALUE and stored.data.get(PENDING_SINCE) == entry.pending_since

    def _now(self) -> int:
        return int(self._clock().timestamp())
