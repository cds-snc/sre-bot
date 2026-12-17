"""The consumer template: a handler re-fetches its entity, checks it may act, acts, and reports.

The handler below is the shape a feature copies. The message names an entity and carries no
data, so the handler re-reads the record; a record that is gone or already done ends the work
with success; a record held by another step returns TRANSIENT_ERROR with retry_after, which
the host turns into the message's visibility; otherwise the handler acts. The host claims the
message before the handler runs, so a redelivery of a handled message never reaches it.

Everything is in memory: the queue on a manual clock, the records store, and the claims.
"""

from datetime import UTC, datetime

from contracts.coordination import IdempotencyStore, ReadFailurePolicy
from contracts.operations import OperationResult, OperationStatus
from contracts.queue import QueueHandlerTable, QueueMessage, parse_message
from contracts.records import KeySchema, RecordStore, RecordTable, SetAttribute
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from infrastructure.queue.consumer import ConsumerHost, QueueBinding
from infrastructure.queue.in_memory import InMemoryQueue
from infrastructure.records.in_memory import InMemoryRecordStore

_TYPE = "incident.declare.later_part.v1"
_INCIDENTS = RecordTable(name="incidents", key=KeySchema(partition="incident_id"))
_VISIBILITY = 120
_NOW = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)


class LaterPartHandler:
    """Finish the later part of a declare for the incident the message names."""

    def __init__(self, records: RecordStore) -> None:
        self._records = records
        self.acted: list[str] = []

    async def __call__(self, message: QueueMessage) -> OperationResult[None]:
        incident_id = message.subject.removeprefix("incident:")
        found = self._records.get(_INCIDENTS, {"incident_id": incident_id})
        if found.status is OperationStatus.NOT_FOUND:
            return OperationResult.success()
        if not found.is_success:
            return OperationResult.error(found.status, found.message or "incident read failed", found.error_code)
        incident = found.data
        if incident.get("later_part_done"):
            return OperationResult.success()
        held_until = incident.get("held_until")
        if held_until is not None and held_until > _NOW.timestamp():
            return OperationResult.transient_error("another step holds the incident", retry_after=held_until - _NOW.timestamp())
        self.acted.append(incident_id)
        self._records.update(_INCIDENTS, {"incident_id": incident_id}, [SetAttribute("later_part_done", True)])
        return OperationResult.success()


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _setup(records: InMemoryRecordStore) -> tuple[ConsumerHost, QueueBinding, InMemoryQueue, LaterPartHandler, _Clock]:
    clock = _Clock()
    queue = InMemoryQueue(visibility_timeout_seconds=_VISIBILITY, clock=clock)
    handler = LaterPartHandler(records)
    handlers = QueueHandlerTable()
    handlers.register(message_type=_TYPE, claim_prefix="incident:later_part", handler=handler)
    binding = QueueBinding("work", queue, lambda body: parse_message(body, known_types=handlers.types()), handlers)
    claims = IdempotencyStore(
        InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=_VISIBILITY),
        read_failure_policy=ReadFailurePolicy.FAIL_CLOSED,
    )
    host = ConsumerHost([binding], claims, max_in_flight=4, wait_seconds=1, shutdown_budget_seconds=5)
    return host, binding, queue, handler, clock


def _message() -> QueueMessage:
    return QueueMessage(
        id="declare_later_part:inc-1", source="incident.response", type=_TYPE, subject="incident:inc-1", time=_NOW
    )


async def test_the_handler_re_fetches_and_acts_once_across_a_redelivery():
    records = InMemoryRecordStore()
    records.put(_INCIDENTS, {"incident_id": "inc-1"})
    host, binding, queue, handler, clock = _setup(records)
    queue.send(_message())
    queue.send(_message())

    await host.poll_once(binding)
    clock.now += _VISIBILITY + 1
    await host.poll_once(binding)

    assert handler.acted == ["inc-1"]
    assert records.get(_INCIDENTS, {"incident_id": "inc-1"}).data["later_part_done"] is True


async def test_a_held_incident_is_retried_after_the_hold():
    records = InMemoryRecordStore()
    records.put(_INCIDENTS, {"incident_id": "inc-1", "held_until": _NOW.timestamp() + 600})
    host, binding, queue, handler, clock = _setup(records)
    queue.send(_message())

    await host.poll_once(binding)
    clock.now += 599
    await host.poll_once(binding)
    assert handler.acted == []

    records.update(_INCIDENTS, {"incident_id": "inc-1"}, [SetAttribute("held_until", _NOW.timestamp())])
    clock.now += 2
    await host.poll_once(binding)

    assert handler.acted == ["inc-1"]


async def test_a_message_about_a_gone_incident_ends_without_acting():
    host, binding, queue, handler, clock = _setup(InMemoryRecordStore())
    queue.send(_message())

    await host.poll_once(binding)
    clock.now += _VISIBILITY + 1

    assert handler.acted == []
    assert queue.receive(max_messages=10, wait_seconds=0).data == ()
