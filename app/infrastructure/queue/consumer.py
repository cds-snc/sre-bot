"""The queue consumer host: one long-poll loop per queue binding on every replica.

Started by the lifespan beside the scheduler when ``[queue] enabled`` is true
(decisions/lifecycle.md). Each received message is parsed at the boundary, claimed on
``<claim_prefix>:<message id>`` with the queue's own dedup window, handed to the one handler
of its type, and then deleted (success or a completed claim), held for ``retry_after``
(``TRANSIENT_ERROR`` with a hint) or left to return after its visibility timeout. A message
that cannot be parsed, or names an unknown type, is left and logged: after the queue's
maximum receive count it moves to the dead-letter queue.

On stop the host receives no more, hands back what it received but has not started
(visibility 0), waits for in-flight handlers within the shutdown budget, and cancels the
rest, whose claims it releases so their messages run again after the visibility timeout; a
claim still being written when the cancellation comes is awaited and released too. A success
whose claim was lost before it completed (``complete`` returns False) leaves the message, so the
redelivery finds the claim completed by its new owner or runs the handler again.
"""

import asyncio
import math
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import structlog

from contracts.coordination import ClaimOutcome, ClaimResult, IdempotencyStore
from contracts.operations import OperationResult, OperationStatus
from contracts.queue import (
    MAX_RECEIVE_BATCH,
    MAX_VISIBILITY_SECONDS,
    MessageParseError,
    QueueHandlerTable,
    QueueMessage,
    QueueService,
    ReceivedMessage,
)

logger = structlog.get_logger(component="queue.consumer")


@dataclass(frozen=True)
class QueueBinding:
    """One queue the host consumes: its parser at the trust boundary and its handlers.

    The work queue's parser is the envelope's strict parser over the registered types; an
    external ingress queue (decisions/reliability.md) brings its own parser.
    """

    name: str
    queue: QueueService
    parse: Callable[[str], QueueMessage]
    handlers: QueueHandlerTable


class ConsumerHost:
    """Poll each binding's queue and dispatch its messages, at most ``max_in_flight`` at once."""

    def __init__(
        self,
        bindings: Sequence[QueueBinding],
        claims: IdempotencyStore,
        *,
        max_in_flight: int,
        wait_seconds: int,
        shutdown_budget_seconds: int,
    ) -> None:
        self._bindings = tuple(bindings)
        self.claims = claims
        self._max_in_flight = max_in_flight
        self._wait_seconds = wait_seconds
        self._budget = shutdown_budget_seconds
        self._stopping = threading.Event()
        self._loops: set[asyncio.Task[None]] = set()
        self._in_flight: set[asyncio.Task[None]] = set()

    def start(self) -> None:
        """Start one polling loop per binding on the running event loop."""
        for binding in self._bindings:
            self._loops.add(asyncio.create_task(self._poll(binding), name=f"queue-consumer-{binding.name}"))
        logger.info("queue_consumer_started", bindings=[binding.name for binding in self._bindings])

    def request_stop(self) -> None:
        """Ask every loop to stop receiving; safe from any thread."""
        self._stopping.set()

    async def stop(self) -> None:
        """Stop receiving, then let in-flight handlers finish within the shutdown budget."""
        self.request_stop()
        deadline = time.monotonic() + self._budget
        if self._loops:
            _, late_loops = await asyncio.wait(self._loops, timeout=self._remaining(deadline))
            for loop in late_loops:
                loop.cancel()
        if self._in_flight:
            _, late = await asyncio.wait(self._in_flight, timeout=self._remaining(deadline))
            for task in late:
                task.cancel()
            if late:
                await asyncio.wait(late)
                logger.warning("queue_consumer_handlers_cancelled", count=len(late))
        logger.info("queue_consumer_stopped")

    async def poll_once(self, binding: QueueBinding) -> None:
        """Receive one batch for ``binding`` and handle it to the end."""
        received = await self._receive(binding, MAX_RECEIVE_BATCH)
        await asyncio.gather(*(self._handle(binding, message) for message in received))

    async def _poll(self, binding: QueueBinding) -> None:
        while not self._stopping.is_set():
            free = self._max_in_flight - len(self._in_flight)
            if free <= 0:
                await asyncio.wait(self._in_flight, return_when=asyncio.FIRST_COMPLETED)
                continue
            received = await self._receive(binding, min(free, MAX_RECEIVE_BATCH))
            if self._stopping.is_set():
                await self._hand_back(binding, received)
                return
            for message in received:
                task = asyncio.create_task(self._handle(binding, message))
                self._in_flight.add(task)
                task.add_done_callback(self._in_flight.discard)
            await asyncio.sleep(0)

    async def _receive(self, binding: QueueBinding, max_messages: int) -> tuple[ReceivedMessage, ...]:
        result = await asyncio.to_thread(binding.queue.receive, max_messages=max_messages, wait_seconds=self._wait_seconds)
        if not result.is_success:
            logger.warning("queue_receive_failed", binding=binding.name, status=result.status.value, reason=result.message)
            await asyncio.sleep(self._wait_seconds)
            return ()
        return result.data or ()

    async def _hand_back(self, binding: QueueBinding, received: Sequence[ReceivedMessage]) -> None:
        for message in received:
            await self._call(binding, "change_visibility", binding.queue.change_visibility, message.receipt, 0)
        if received:
            logger.info("queue_messages_handed_back", binding=binding.name, count=len(received))

    async def _handle(self, binding: QueueBinding, received: ReceivedMessage) -> None:
        try:
            message = binding.parse(received.body)
        except MessageParseError as exc:
            logger.warning(
                "queue_message_unreadable", binding=binding.name, receive_count=received.receive_count, reason=str(exc)
            )
            return
        registration = binding.handlers.get(message.type)
        if registration is None:
            logger.warning("queue_message_unreadable", binding=binding.name, reason=f"no handler for {message.type}")
            return
        key = f"{registration.claim_prefix}:{message.id}"
        with structlog.contextvars.bound_contextvars(
            message_id=message.id, message_type=message.type, correlation_id=message.correlation_id
        ):
            claim = await self._claim(key)
            if claim.result is ClaimResult.COMPLETED:
                logger.info("queue_message_duplicate", binding=binding.name)
                await self._call(binding, "delete", binding.queue.delete, received.receipt)
                return
            if claim.claim_token is None:
                return
            token = claim.claim_token
            try:
                outcome = await registration.handler(message)
            except asyncio.CancelledError:
                await asyncio.shield(asyncio.to_thread(self.claims.release, key, token))
                raise
            except Exception as exc:
                logger.exception("queue_handler_failed", binding=binding.name, reason=type(exc).__name__)
                await asyncio.to_thread(self.claims.release, key, token)
                return
            await self._settle(binding, received, key, token, outcome)

    async def _claim(self, key: str) -> ClaimOutcome:
        """Claim ``key``; a cancellation during the call waits for it and releases what it acquired."""
        claiming = asyncio.ensure_future(asyncio.to_thread(self.claims.claim, key))
        try:
            return await asyncio.shield(claiming)
        except asyncio.CancelledError:
            acquired = await asyncio.shield(claiming)
            if acquired.claim_token is not None:
                await asyncio.shield(asyncio.to_thread(self.claims.release, key, acquired.claim_token))
            raise

    async def _settle(
        self, binding: QueueBinding, received: ReceivedMessage, key: str, token: str, outcome: OperationResult[None]
    ) -> None:
        if outcome.is_success:
            if not await asyncio.to_thread(self.claims.complete, key, {}, token):
                logger.warning("queue_claim_lost", binding=binding.name, receive_count=received.receive_count)
                return
            await self._call(binding, "delete", binding.queue.delete, received.receipt)
            return
        await asyncio.to_thread(self.claims.release, key, token)
        logger.warning(
            "queue_handler_failed",
            binding=binding.name,
            status=outcome.status.value,
            error_code=outcome.error_code,
            reason=outcome.message,
            receive_count=received.receive_count,
        )
        if outcome.status is OperationStatus.TRANSIENT_ERROR and outcome.retry_after is not None:
            hold = min(max(math.ceil(outcome.retry_after), 0), MAX_VISIBILITY_SECONDS)
            await self._call(binding, "change_visibility", binding.queue.change_visibility, received.receipt, hold)

    async def _call(
        self, binding: QueueBinding, operation: str, call: Callable[..., OperationResult[None]], *args: object
    ) -> None:
        result = await asyncio.to_thread(call, *args)
        if not result.is_success:
            logger.warning("queue_call_failed", binding=binding.name, operation=operation, reason=result.message)

    @staticmethod
    def _remaining(deadline: float) -> float:
        return max(deadline - time.monotonic(), 0.0)
