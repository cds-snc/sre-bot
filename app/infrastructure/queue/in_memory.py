"""In-memory queue and dead-letter redrive: the fakes of the queue contract.

The queue keeps SQS Standard's observable rules on an injectable monotonic clock: a received
message is hidden for the visibility timeout, each receive counts, and a receive attempt on a
message already received ``max_receive_count`` times moves it to the dead-letter list instead.
"""

import itertools
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.queue import (
    DeadLetterRedrive,
    QueueMessage,
    QueueService,
    ReceivedMessage,
    RedriveStarted,
    check_delay,
    check_receive,
    check_visibility,
    encode_message,
)


@dataclass
class _Stored:
    body: str
    visible_at: float
    receive_count: int = 0
    receipt: str | None = None


class InMemoryQueue(QueueService):
    """A work queue and its dead-letter list in process memory."""

    def __init__(
        self,
        *,
        visibility_timeout_seconds: int = 30,
        max_receive_count: int = 5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._visibility = visibility_timeout_seconds
        self._max_receive_count = max_receive_count
        self._clock = clock
        self._messages: list[_Stored] = []
        self._dead: list[str] = []
        self._receipts = itertools.count(1)

    @override
    def send(self, message: QueueMessage, *, delay_seconds: int = 0) -> OperationResult[None]:
        check_delay(delay_seconds)
        self._messages.append(_Stored(body=encode_message(message), visible_at=self._clock() + delay_seconds))
        return OperationResult.success()

    @override
    def receive(self, *, max_messages: int, wait_seconds: int) -> OperationResult[tuple[ReceivedMessage, ...]]:
        check_receive(max_messages, wait_seconds)
        now = self._clock()
        received: list[ReceivedMessage] = []
        for stored in list(self._messages):
            if len(received) == max_messages:
                break
            if stored.visible_at > now:
                continue
            if stored.receive_count >= self._max_receive_count:
                self._messages.remove(stored)
                self._dead.append(stored.body)
                continue
            stored.receive_count += 1
            stored.visible_at = now + self._visibility
            stored.receipt = f"receipt-{next(self._receipts)}"
            received.append(ReceivedMessage(body=stored.body, receipt=stored.receipt, receive_count=stored.receive_count))
        return OperationResult.success(data=tuple(received))

    @override
    def delete(self, receipt: str) -> OperationResult[None]:
        self._messages = [stored for stored in self._messages if stored.receipt != receipt]
        return OperationResult.success()

    @override
    def change_visibility(self, receipt: str, seconds: int) -> OperationResult[None]:
        check_visibility(seconds)
        for stored in self._messages:
            if stored.receipt == receipt:
                stored.visible_at = self._clock() + seconds
                return OperationResult.success()
        return OperationResult.error(OperationStatus.PERMANENT_ERROR, "no in-flight message holds this receipt")

    def dead_letter_bodies(self) -> list[str]:
        """The bodies in the dead-letter list, oldest first."""
        return list(self._dead)

    def redrive_dead_letters(self) -> int:
        """Move every dead letter back to the queue with a fresh receive count; return how many."""
        moved = len(self._dead)
        now = self._clock()
        self._messages.extend(_Stored(body=body, visible_at=now) for body in self._dead)
        self._dead.clear()
        return moved


class InMemoryDeadLetterRedrive(DeadLetterRedrive):
    """Redrive over an InMemoryQueue; ``running`` stands for a move task still in progress."""

    def __init__(self, queue: InMemoryQueue) -> None:
        self._queue = queue
        self._handles = itertools.count(1)
        self.running = False

    @override
    def start(self) -> OperationResult[RedriveStarted]:
        if self.running:
            return OperationResult.error(OperationStatus.PERMANENT_ERROR, "a redrive is already running", ErrorCode.INVALID_STATE)
        self._queue.redrive_dead_letters()
        return OperationResult.success(data=RedriveStarted(task_handle=f"redrive-{next(self._handles)}"))
