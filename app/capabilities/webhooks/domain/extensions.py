"""What features contribute to the webhooks capability (decisions/webhooks.md 5a Extension point).

Consumers by event type and handlers by id, collected once at startup. The contracts are
platform-neutral: a consumer offers actions as wording and ids, each platform's poster
renders them, and a click lands on the consumer's own platform entrypoint.

Both report an ``OperationResult`` (decisions/operation-result.md): a transient error is retried
with its ``retry_after``, any other failure dead-letters the item, and an exception is a bug,
retried to the attempt cap.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from capabilities.webhooks.domain.events import EventType, InboundEvent
from contracts.languages import MultilingualText
from contracts.operations import OperationResult
from contracts.services import ServiceScopeOpener


@dataclass(frozen=True)
class EventAction:
    """An action a consumer offers on a posted event (a triage button).

    ``action_id`` starts with the contributing plugin's entry-point name and a dot, so a
    click reaches that plugin's handler only; ``value`` is what the click carries back;
    ``label`` is the bot's wording, one part per language.
    """

    action_id: str
    value: str
    label: MultilingualText

    def __post_init__(self) -> None:
        if not self.action_id or not self.value:
            raise ValueError("an action needs an id and a value")


class StepLog(Protocol):
    """The finished steps of one consumer or handler, kept on the inbox item."""

    @property
    def steps(self) -> frozenset[str]:
        """The steps recorded by this and earlier attempts."""
        ...

    async def record(self, name: str) -> bool:
        """Record ``name``; False when it was not written, so the attempt starts no effect that depends on it."""
        ...


@dataclass(frozen=True)
class EventContext:
    """What a consumer or handler gets beside the event: the inbox item, a scope opener and its steps.

    The event itself carries the delivery id (``id``) and the instance (``source``). Code with
    several effects records each one as it is confirmed, so a retry, a takeover or a replay
    of the item repeats none of them (decisions/reliability.md).
    """

    item_id: str
    service_scopes: ServiceScopeOpener
    step_log: StepLog

    @property
    def steps(self) -> frozenset[str]:
        """The steps already recorded on the item for this consumer or handler."""
        return self.step_log.steps

    async def record_step(self, name: str) -> bool:
        """Record a confirmed step; False when the item was lost or the write failed."""
        return await self.step_log.record(name)


@runtime_checkable
class EventConsumer(Protocol):
    """Receives each event of its types once, and may offer actions on the posted message."""

    @property
    def event_types(self) -> frozenset[EventType]:
        """The event types this consumer receives."""
        ...

    def actions(self, event: InboundEvent, languages: Sequence[str]) -> tuple[EventAction, ...]:
        """Return the actions to offer on ``event``, worded in ``languages``; called only where triage applies."""
        ...

    async def consume(self, event: InboundEvent, context: EventContext) -> OperationResult[None]:
        """Act on ``event`` and report it; opens its own scope from ``context.service_scopes``."""
        ...


@runtime_checkable
class EventHandler(Protocol):
    """Code a sender kind names with ``handler:``; it runs from the inbox item."""

    @property
    def handler_id(self) -> str:
        """The dotted id sender kinds name."""
        ...

    async def handle(self, event: InboundEvent, context: EventContext) -> OperationResult[None]:
        """Act on ``event`` and report it; runs from the inbox item, so a redelivery cannot act twice."""
        ...
