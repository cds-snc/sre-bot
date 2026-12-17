"""The consumer host's start and stop: in-flight handlers finish, unstarted messages go back.

The host runs its real loop over the in-memory queue. A queue wrapper asks the host to stop
from inside a receive, so the batch that receive returns is the "received but unstarted" one
the host must hand back; a handler gated on an event stands for one still in flight when the
stop comes. A store whose claim waits on a gate stands for a claim still in DynamoDB when the
cancellation comes. Assertions read the queue afterwards (receive counts and visibility) and
whether a fresh claim on the message's key succeeds.
"""

import asyncio
import threading
from datetime import UTC, datetime

import pytest

from contracts.coordination import ClaimOutcome, IdempotencyStore, ReadFailurePolicy
from contracts.operations import OperationResult
from contracts.queue import QueueHandlerTable, QueueMessage, ReceivedMessage, parse_message
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from infrastructure.queue.consumer import ConsumerHost, QueueBinding
from infrastructure.queue.in_memory import InMemoryQueue

_TYPE = "tests.queue.ping.v1"


def _message(number: int) -> QueueMessage:
    return QueueMessage(
        id=f"ping:item-{number}",
        source="tests.queue",
        type=_TYPE,
        subject=f"item:{number}",
        time=datetime(2026, 12, 17, 18, 0, tzinfo=UTC),
    )


class _StopDuringReceive(InMemoryQueue):
    """Asks the host to stop while a receive is in progress, as a SIGTERM during a long poll would."""

    host: ConsumerHost | None = None
    stop_requested = False

    def receive(self, *, max_messages: int, wait_seconds: int):  # type: ignore[override]
        result = super().receive(max_messages=max_messages, wait_seconds=wait_seconds)
        if self.host is not None and result.data:
            self.host.request_stop()
            self.stop_requested = True
        return result


def _build(queue: InMemoryQueue, handler, *, budget: int = 5) -> ConsumerHost:  # type: ignore[no-untyped-def]
    handlers = QueueHandlerTable()
    handlers.register(message_type=_TYPE, claim_prefix="tests:ping", handler=handler)
    binding = QueueBinding(
        name="work", queue=queue, parse=lambda body: parse_message(body, known_types=handlers.types()), handlers=handlers
    )
    claims = IdempotencyStore(
        InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300),
        read_failure_policy=ReadFailurePolicy.FAIL_CLOSED,
    )
    return ConsumerHost([binding], claims, max_in_flight=4, wait_seconds=1, shutdown_budget_seconds=budget)


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _receive_all(queue: InMemoryQueue) -> tuple[ReceivedMessage, ...]:
    return queue.receive(max_messages=10, wait_seconds=0).data or ()


async def test_messages_received_after_the_stop_request_are_handed_back_unhandled():
    calls: list[QueueMessage] = []

    async def handler(message: QueueMessage) -> OperationResult[None]:
        calls.append(message)
        return OperationResult.success()

    queue = _StopDuringReceive(visibility_timeout_seconds=120)
    host = _build(queue, handler)
    queue.host = host
    for number in (1, 2):
        queue.send(_message(number))

    host.start()
    while not queue.stop_requested:
        await asyncio.sleep(0.01)
    await asyncio.wait_for(host.stop(), timeout=5)

    assert calls == []
    back = _receive_all(queue)
    assert sorted(parse_message(message.body).id for message in back) == ["ping:item-1", "ping:item-2"]
    assert all(message.receive_count == 2 for message in back)


async def test_a_handler_in_flight_at_stop_finishes_and_its_message_is_deleted():
    started, release = asyncio.Event(), asyncio.Event()

    async def handler(message: QueueMessage) -> OperationResult[None]:
        started.set()
        await release.wait()
        return OperationResult.success()

    clock = _Clock()
    queue = InMemoryQueue(visibility_timeout_seconds=120, clock=clock)
    host = _build(queue, handler)
    queue.send(_message(1))

    host.start()
    await asyncio.wait_for(started.wait(), timeout=5)
    stopping = asyncio.create_task(host.stop())
    await asyncio.sleep(0)
    release.set()
    await asyncio.wait_for(stopping, timeout=5)
    clock.now += 121

    assert _receive_all(queue) == ()


async def test_a_handler_still_running_when_the_budget_ends_is_cancelled_and_its_message_returns():
    started = asyncio.Event()
    cancelled: list[bool] = []

    async def handler(message: QueueMessage) -> OperationResult[None]:
        started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return OperationResult.success()

    clock = _Clock()
    queue = InMemoryQueue(visibility_timeout_seconds=120, clock=clock)
    host = _build(queue, handler, budget=1)
    queue.send(_message(1))

    host.start()
    await asyncio.wait_for(started.wait(), timeout=5)
    await asyncio.wait_for(host.stop(), timeout=5)
    clock.now += 121

    assert cancelled == [True]
    assert [parse_message(message.body).id for message in _receive_all(queue)] == ["ping:item-1"]
    assert host.claims.claim("tests:ping:ping:item-1").claim_token is not None


class _GatedClaim(InMemoryConditionalWriteStore):
    """Holds each claim until the gate opens, then claims, as a slow DynamoDB write would."""

    def __init__(self) -> None:
        super().__init__(record_ttl_seconds=3600, in_progress_ttl_seconds=300)
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.claimed = threading.Event()

    def claim(self, key: str) -> ClaimOutcome:
        self.entered.set()
        self.gate.wait(5)
        outcome = super().claim(key)
        self.claimed.set()
        return outcome


async def test_a_cancellation_during_the_claim_releases_the_claim_it_acquired():
    store = _GatedClaim()
    clock = _Clock()
    queue = InMemoryQueue(visibility_timeout_seconds=120, clock=clock)
    handlers = QueueHandlerTable()
    handled: list[QueueMessage] = []

    async def handler(message: QueueMessage) -> OperationResult[None]:
        handled.append(message)
        return OperationResult.success()

    handlers.register(message_type=_TYPE, claim_prefix="tests:ping", handler=handler)
    binding = QueueBinding(
        name="work", queue=queue, parse=lambda body: parse_message(body, known_types=handlers.types()), handlers=handlers
    )
    claims = IdempotencyStore(store, read_failure_policy=ReadFailurePolicy.FAIL_CLOSED)
    host = ConsumerHost([binding], claims, max_in_flight=4, wait_seconds=1, shutdown_budget_seconds=1)
    queue.send(_message(1))

    polling = asyncio.create_task(host.poll_once(binding))
    await asyncio.to_thread(store.entered.wait, 5)
    polling.cancel()
    await asyncio.sleep(0)
    store.gate.set()
    with pytest.raises(asyncio.CancelledError):
        await polling
    await asyncio.to_thread(store.claimed.wait, 5)

    assert handled == []
    assert claims.claim("tests:ping:ping:item-1").claim_token is not None
