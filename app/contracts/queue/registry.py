"""The registry every queue handler registers through, once per message type.

Messages are commands: each type has exactly one handler (decisions/plugin-architecture.md),
registered at startup through the ``register_queue_handlers`` hook. The host claims each
message on ``<claim_prefix>:<message id>`` before the handler runs and completes or releases
the claim after it, so a handler only re-fetches, authorizes and acts.
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, override

from contracts.operations import OperationResult
from contracts.queue.message import TYPE_PATTERN, QueueMessage

type QueueHandler = Callable[[QueueMessage], Awaitable[OperationResult[None]]]
"""Handle one message. Success deletes it; ``TRANSIENT_ERROR`` with ``retry_after`` holds it
that long; any other failure, or a raise, returns it to the queue, and after the queue's
maximum receive count it moves to the dead-letter queue."""

_CLAIM_PREFIX = re.compile(r"^[a-z][a-z0-9_]*:[a-z][a-z0-9_]*$")


class DuplicateQueueHandlerError(ValueError):
    """A second handler was registered for a message type; the startup stops."""


@dataclass(frozen=True, slots=True)
class QueueRegistration:
    """A message type's handler and the claim prefix ``<feature>:<intent>`` it is deduplicated under."""

    message_type: str
    claim_prefix: str
    handler: QueueHandler


class QueueHandlerRegistry(Protocol):
    """Registration boundary for queue handlers, implemented by the host."""

    def register(self, *, message_type: str, claim_prefix: str, handler: QueueHandler) -> None:
        """Register the one handler of ``message_type``.

        Raises:
            DuplicateQueueHandlerError: The type already has a handler.
            ValueError: The type or the claim prefix is malformed.
        """
        ...


def check_registration(message_type: str, claim_prefix: str) -> None:
    """Raise ValueError when a message type or claim prefix is malformed."""
    if not TYPE_PATTERN.fullmatch(message_type):
        raise ValueError(f"message_type {message_type!r} does not match {TYPE_PATTERN.pattern}")
    if not _CLAIM_PREFIX.fullmatch(claim_prefix):
        raise ValueError(f"claim_prefix {claim_prefix!r} is not <feature>:<intent>")


class QueueHandlerTable(QueueHandlerRegistry):
    """One registration per message type."""

    def __init__(self) -> None:
        self._registrations: dict[str, QueueRegistration] = {}

    @override
    def register(self, *, message_type: str, claim_prefix: str, handler: QueueHandler) -> None:
        check_registration(message_type, claim_prefix)
        if message_type in self._registrations:
            raise DuplicateQueueHandlerError(f"a handler for {message_type} is already registered")
        self._registrations[message_type] = QueueRegistration(
            message_type=message_type, claim_prefix=claim_prefix, handler=handler
        )

    def get(self, message_type: str) -> QueueRegistration | None:
        """The registration of ``message_type``, or None."""
        return self._registrations.get(message_type)

    def types(self) -> frozenset[str]:
        """Every registered message type."""
        return frozenset(self._registrations)
