"""Unit tests for what a handler or consumer reports, and for the steps a handler records.

Stub strategy: the processor of ``processor_fakes`` over the in-memory records fake, with a
scripted handler. Assertions read the item's stored state, so each covers what a retry, a
takeover or a replay would find.
"""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.webhooks.api import EventContext, InboundEvent
from capabilities.webhooks.domain.inbox import ItemState, claimed
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.unit.capabilities.webhooks.conftest import kind_document
from tests.unit.capabilities.webhooks.processor_fakes import START, World, delivery, instance, world

pytestmark = pytest.mark.unit

type Act = Callable[[EventContext], Awaitable[OperationResult[None]]]


class Handler:
    handler_id = "leak.revoke"

    def __init__(self, *acts: Act) -> None:
        self.acts = list(acts)
        self.calls = 0

    async def handle(self, event: InboundEvent, context: EventContext) -> OperationResult[None]:
        act = self.acts[min(self.calls, len(self.acts) - 1)]
        self.calls += 1
        return await act(context)


def _returns(result: OperationResult[None]) -> Act:
    async def act(context: EventContext) -> OperationResult[None]:
        return result

    return act


def _world(handler: Handler, *, records: InMemoryRecordStore | None = None, **changes: Any) -> World:
    return world(
        instance_=instance(sender_kinds=("leak",), destinations=(), **changes),
        kinds=[kind_document(id="leak", handler=Handler.handler_id)],
        handlers={Handler.handler_id: handler},
        jitter=lambda: 0.0,
        records=records,
    )


async def _ingest(made: World) -> None:
    await made.processor.ingest(made.instances.instances["ref-1"], delivery())


async def _sweep_later(made: World, **later: int) -> None:
    made.clock.now += timedelta(**later)
    await made.processor.sweep()


async def test_a_successful_handler_finishes_the_item() -> None:
    made = _world(Handler(_returns(OperationResult.success())))

    await _ingest(made)

    item = await made.item()
    assert item.state is ItemState.DONE
    assert "handler:leak.revoke" in item.done_targets


async def test_a_transient_result_is_retried_no_sooner_than_its_retry_after() -> None:
    made = _world(Handler(_returns(OperationResult.transient_error("busy", retry_after=120))))

    await _ingest(made)

    item = await made.item()
    assert (item.state, item.due_at) == (ItemState.RETRY, int(START.timestamp()) + 120)


@pytest.mark.parametrize("status", [OperationStatus.PERMANENT_ERROR, OperationStatus.UNAUTHORIZED, OperationStatus.NOT_FOUND])
async def test_a_permanent_result_dead_letters_at_once_at_error(status: OperationStatus) -> None:
    handler = Handler(_returns(OperationResult.error(status=status, message="no", error_code=ErrorCode.HTTP_ERROR)))
    made = _world(handler)

    with capture_logs() as logs:
        await _ingest(made)

    assert (await made.item()).state is ItemState.DEAD
    assert handler.calls == 1
    (dead,) = [entry for entry in logs if entry["event"] == "webhook_dead_lettered"]
    assert dead["log_level"] == "error"


async def test_an_exception_is_a_bug_and_is_retried() -> None:
    async def boom(context: EventContext) -> OperationResult[None]:
        raise RuntimeError("bug")

    made = _world(Handler(boom))

    await _ingest(made)

    assert (await made.item()).state is ItemState.RETRY


async def test_a_consumer_permanent_result_dead_letters_the_item() -> None:
    made = world(instance_=instance(destinations=()))
    made.consumer.results = [OperationResult.permanent_error("no")]

    await made.processor.ingest(made.instances.instances["ref-1"], delivery())

    assert (await made.item()).state is ItemState.DEAD


async def test_a_recorded_step_is_seen_by_every_later_attempt() -> None:
    """Steps live on the item, so they outlast the hour a completed coordination claim is kept."""
    seen: list[frozenset[str]] = []

    async def first(context: EventContext) -> OperationResult[None]:
        assert await context.record_step("revoked")
        return OperationResult.transient_error("announcement failed")

    async def later(context: EventContext) -> OperationResult[None]:
        seen.append(context.steps)
        return OperationResult.success()

    made = _world(Handler(first, later))
    await _ingest(made)
    await _sweep_later(made, days=2)

    assert seen == [frozenset({"revoked"})]
    assert (await made.item()).state is ItemState.DONE


async def test_a_step_recorded_in_this_attempt_is_visible_in_it() -> None:
    async def act(context: EventContext) -> OperationResult[None]:
        assert context.steps == frozenset()
        await context.record_step("revoked")
        assert context.steps == frozenset({"revoked"})
        return OperationResult.success()

    made = _world(Handler(act))
    await _ingest(made)

    assert (await made.item()).state is ItemState.DONE


async def test_a_dead_item_put_back_to_retry_keeps_its_steps() -> None:
    """What a replay writes: attempts reset, state retry, finished steps untouched."""
    seen: list[frozenset[str]] = []

    async def first(context: EventContext) -> OperationResult[None]:
        await context.record_step("revoked")
        return OperationResult.permanent_error("channel_not_found")

    async def later(context: EventContext) -> OperationResult[None]:
        seen.append(context.steps)
        return OperationResult.success()

    made = _world(Handler(first, later))
    await _ingest(made)
    dead = await made.item()
    assert dead.state is ItemState.DEAD
    await made.inbox.replace(dead, replace(dead, state=ItemState.RETRY, due_at=int(START.timestamp()), attempts=0))
    await _sweep_later(made, hours=3)

    assert seen == [frozenset({"revoked"})]
    assert (await made.item()).state is ItemState.DONE


async def test_a_lost_item_records_no_step_and_settles_nothing() -> None:
    """Another worker took the item over: the attempt that lost it changes nothing more."""
    outcomes: list[bool] = []
    made: World

    async def act(context: EventContext) -> OperationResult[None]:
        current = await made.item()
        taken = claimed(current, owner="other", now=made.clock.now, lease_seconds=35)
        await made.inbox.replace(current, taken)
        outcomes.append(await context.record_step("revoked"))
        return OperationResult.success()

    made = _world(Handler(act))
    await _ingest(made)

    item = await made.item()
    assert outcomes == [False]
    assert (item.owner, item.state) == ("other", ItemState.PROCESSING)
    assert not any(target.startswith("handler:") for target in item.done_targets)


class _StepsDown(InMemoryRecordStore):
    def update(self, *args: Any, **kwargs: Any) -> OperationResult:
        return OperationResult.transient_error("throttled")


async def test_a_step_that_cannot_be_written_reports_false() -> None:
    outcomes: list[bool] = []

    async def act(context: EventContext) -> OperationResult[None]:
        outcomes.append(await context.record_step("revoked"))
        return OperationResult.success()

    await _ingest(_world(Handler(act), records=_StepsDown()))

    assert outcomes == [False]


class _StepsDownOnce(InMemoryRecordStore):
    down = False

    def update(self, *args: Any, **kwargs: Any) -> OperationResult:
        if self.down:
            return OperationResult.transient_error("throttled")
        return super().update(*args, **kwargs)


async def test_a_handler_that_succeeds_after_a_failed_step_write_is_done_and_not_run_again() -> None:
    """The store fails the step write only: the handler's own target and the item's end are still written."""
    records = _StepsDownOnce()

    async def act(context: EventContext) -> OperationResult[None]:
        records.down = True
        recorded = await context.record_step("announced")
        records.down = False
        assert recorded is False
        return OperationResult.success()

    handler = Handler(act)
    made = _world(handler, records=records)
    await _ingest(made)
    await _sweep_later(made, hours=3)

    item = await made.item()
    assert item.state is ItemState.DONE
    assert "handler:leak.revoke" in item.done_targets
    assert handler.calls == 1
