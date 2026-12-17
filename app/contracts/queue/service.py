"""The queue hosting contract: a point-to-point work queue with a dead-letter queue behind it.

Delivery is at least once and possibly out of order (decisions/reliability.md, Queuing): a
message returns after its visibility timeout unless it is deleted, and moves to the
dead-letter queue after the queue's maximum receive count. Features do not call ``send``
directly: they write an outbox entry with their own change (``Outbox``) and register a
handler; ``send`` is for the outbox relay and for a record that is itself the durable item.
"""

from dataclasses import dataclass
from typing import Protocol

from contracts.operations import OperationResult
from contracts.queue.message import QueueMessage

MAX_DELAY_SECONDS = 900
MAX_VISIBILITY_SECONDS = 43_200
MAX_RECEIVE_BATCH = 10
MAX_WAIT_SECONDS = 20


@dataclass(frozen=True, slots=True)
class ReceivedMessage:
    """One received message.

    Attributes:
        body: The envelope's JSON text, parsed by the consumer at its boundary.
        receipt: The handle for ``delete`` and ``change_visibility`` of this receive.
        receive_count: How many times the queue has handed it out, this receive included.
    """

    body: str
    receipt: str
    receive_count: int


class QueueService(Protocol):
    """One work queue.

    Every method returns an OperationResult for queue failures and raises ValueError for an
    argument outside the queue's bounds, which is a programming error.
    """

    def send(self, message: QueueMessage, *, delay_seconds: int = 0) -> OperationResult[None]:
        """Send a message, held back ``delay_seconds`` (0 to 900)."""
        ...

    def receive(self, *, max_messages: int, wait_seconds: int) -> OperationResult[tuple[ReceivedMessage, ...]]:
        """Receive up to ``max_messages`` (1 to 10), waiting up to ``wait_seconds`` (0 to 20) for one."""
        ...

    def delete(self, receipt: str) -> OperationResult[None]:
        """Delete a received message: it never returns."""
        ...

    def change_visibility(self, receipt: str, seconds: int) -> OperationResult[None]:
        """Hide a received message for ``seconds`` (0 to 43,200) from now; 0 hands it back at once."""
        ...


@dataclass(frozen=True, slots=True)
class RedriveStarted:
    """A move of the dead-letter queue's messages back to the queue they came from."""

    task_handle: str


class DeadLetterRedrive(Protocol):
    """Replay of the dead-letter queue, an audited operator action (decisions/reliability.md)."""

    def start(self) -> OperationResult[RedriveStarted]:
        """Start moving every dead letter back to its source queue.

        Returns a ``PERMANENT_ERROR`` with error code ``INVALID_STATE`` when a move is
        already running.
        """
        ...


def check_delay(delay_seconds: int) -> None:
    """Raise ValueError when a send delay is outside the queue's bounds."""
    if not 0 <= delay_seconds <= MAX_DELAY_SECONDS:
        raise ValueError(f"delay_seconds {delay_seconds} is outside 0 to {MAX_DELAY_SECONDS}")


def check_visibility(seconds: int) -> None:
    """Raise ValueError when a visibility timeout is outside the queue's bounds."""
    if not 0 <= seconds <= MAX_VISIBILITY_SECONDS:
        raise ValueError(f"visibility {seconds} is outside 0 to {MAX_VISIBILITY_SECONDS} seconds")


def check_receive(max_messages: int, wait_seconds: int) -> None:
    """Raise ValueError when a receive's batch or wait is outside the queue's bounds."""
    if not 1 <= max_messages <= MAX_RECEIVE_BATCH:
        raise ValueError(f"max_messages {max_messages} is outside 1 to {MAX_RECEIVE_BATCH}")
    if not 0 <= wait_seconds <= MAX_WAIT_SECONDS:
        raise ValueError(f"wait_seconds {wait_seconds} is outside 0 to {MAX_WAIT_SECONDS}")
