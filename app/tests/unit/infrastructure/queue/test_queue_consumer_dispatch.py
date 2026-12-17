"""The consumer host's dispatch: claim, handle, then delete, hold or hand back.

The host runs over the in-memory queue on a manual clock and an idempotency store on the
in-memory conditional-write store (or a subclass that reports every completion as a lost
claim). Handlers are async stubs that count their calls. Each case
drives one ``poll_once`` and asserts through the queue (what a later receive returns, after
the clock moves) and the handler's call count, never through the host's internals.
"""

from datetime import UTC, datetime
from typing import Any

import pytest
from structlog.testing import capture_logs

from contracts.coordination import IdempotencyStore, ReadFailurePolicy
from contracts.operations import OperationResult, OperationStatus
from contracts.queue import QueueHandlerTable, QueueMessage, parse_message
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from infrastructure.queue.consumer import ConsumerHost, QueueBinding
from infrastructure.queue.in_memory import InMemoryQueue

_TYPE = "tests.queue.ping.v1"
_VISIBILITY = 120


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class _Handler:
    """Returns the queued outcomes in order (the last one repeats) and counts calls."""

    def __init__(self, *outcomes: OperationResult[None] | Exception) -> None:
        self._outcomes = list(outcomes) or [OperationResult.success()]
        self.calls: list[QueueMessage] = []

    async def __call__(self, message: QueueMessage) -> OperationResult[None]:
        self.calls.append(message)
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _message(number: int = 1) -> QueueMessage:
    return QueueMessage(
        id=f"ping:item-{number}",
        source="tests.queue",
        type=_TYPE,
        subject=f"item:{number}",
        time=datetime(2026, 12, 17, 18, 0, tzinfo=UTC),
    )


class _ClaimLostOnComplete(InMemoryConditionalWriteStore):
    """Reports every completion as a lost claim, as a claim taken over after its expiry would."""

    def complete(self, key: str, outcome: dict[str, Any], claim_token: str) -> bool:
        return False


def _host(
    handler: _Handler, clock: _Clock, store: InMemoryConditionalWriteStore | None = None
) -> tuple[ConsumerHost, InMemoryQueue, QueueBinding]:
    queue = InMemoryQueue(visibility_timeout_seconds=_VISIBILITY, max_receive_count=5, clock=clock)
    handlers = QueueHandlerTable()
    handlers.register(message_type=_TYPE, claim_prefix="tests:ping", handler=handler)
    binding = QueueBinding(
        name="work",
        queue=queue,
        parse=lambda body: parse_message(body, known_types=handlers.types()),
        handlers=handlers,
    )
    claims = IdempotencyStore(
        store or InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300),
        read_failure_policy=ReadFailurePolicy.FAIL_CLOSED,
    )
    host = ConsumerHost([binding], claims, max_in_flight=4, wait_seconds=1, shutdown_budget_seconds=5)
    return host, queue, binding


def _visible(queue: InMemoryQueue) -> list[QueueMessage]:
    received = queue.receive(max_messages=10, wait_seconds=0).data or ()
    for message in received:
        queue.change_visibility(message.receipt, 0)
    return [parse_message(message.body) for message in received]


def _events(captured: list[dict[str, object]], name: str) -> list[dict[str, object]]:
    return [event for event in captured if event["event"] == name]


async def test_a_handled_message_is_deleted():
    clock, handler = _Clock(), _Handler()
    host, queue, binding = _host(handler, clock)
    queue.send(_message())

    await host.poll_once(binding)
    clock.now += _VISIBILITY + 1

    assert len(handler.calls) == 1
    assert _visible(queue) == []


async def test_a_message_sent_twice_runs_its_handler_once():
    clock, handler = _Clock(), _Handler()
    host, queue, binding = _host(handler, clock)
    queue.send(_message())
    queue.send(_message())

    await host.poll_once(binding)
    clock.now += _VISIBILITY + 1
    await host.poll_once(binding)
    clock.now += _VISIBILITY + 1

    assert len(handler.calls) == 1
    assert _visible(queue) == []


async def test_a_transient_error_with_retry_after_holds_the_message_that_long():
    clock = _Clock()
    handler = _Handler(OperationResult.transient_error("busy", retry_after=300), OperationResult.success())
    host, queue, binding = _host(handler, clock)
    queue.send(_message())

    await host.poll_once(binding)
    clock.now += 299
    assert _visible(queue) == []
    clock.now += 2
    await host.poll_once(binding)

    assert len(handler.calls) == 2
    clock.now += _VISIBILITY + 1
    assert _visible(queue) == []


@pytest.mark.parametrize(
    "failure",
    [
        RuntimeError("handler bug"),
        OperationResult.error(OperationStatus.PERMANENT_ERROR, "refused"),
        OperationResult.transient_error("busy"),
    ],
    ids=["raise", "permanent", "transient_without_hint"],
)
async def test_a_failed_handler_releases_the_claim_and_the_message_returns(failure: object):
    clock = _Clock()
    handler = _Handler(failure, OperationResult.success())  # type: ignore[arg-type]
    host, queue, binding = _host(handler, clock)
    queue.send(_message())

    with capture_logs() as captured:
        await host.poll_once(binding)
    clock.now += _VISIBILITY + 1
    await host.poll_once(binding)

    assert len(handler.calls) == 2
    assert _events(captured, "queue_handler_failed")


async def test_an_unknown_type_is_left_on_the_queue_and_logged():
    clock, handler = _Clock(), _Handler()
    host, queue, binding = _host(handler, clock)
    unknown = QueueMessage(
        id="other:1", source="tests.queue", type="tests.queue.other.v1", subject="item:1", time=_message().time
    )
    queue.send(unknown)

    with capture_logs() as captured:
        await host.poll_once(binding)
    clock.now += _VISIBILITY + 1

    assert handler.calls == []
    assert _visible(queue) == [unknown]
    (event,) = _events(captured, "queue_message_unreadable")
    assert event["binding"] == "work"
    assert "unknown type" in str(event["reason"])


async def test_a_message_claimed_elsewhere_is_left_for_its_owner():
    clock, handler = _Clock(), _Handler()
    host, queue, binding = _host(handler, clock)
    queue.send(_message())
    other = host.claims.claim("tests:ping:ping:item-1")
    assert other.claim_token is not None

    await host.poll_once(binding)
    clock.now += _VISIBILITY + 1

    assert handler.calls == []
    assert _visible(queue) == [_message()]


async def test_a_success_whose_claim_was_lost_leaves_the_message_for_redelivery():
    clock, handler = _Clock(), _Handler()
    store = _ClaimLostOnComplete(record_ttl_seconds=3600, in_progress_ttl_seconds=300)
    host, queue, binding = _host(handler, clock, store)
    queue.send(_message())

    with capture_logs() as captured:
        await host.poll_once(binding)
    clock.now += _VISIBILITY + 1

    assert len(handler.calls) == 1
    assert _visible(queue) == [_message()]
    (event,) = _events(captured, "queue_claim_lost")
    assert event["binding"] == "work"
