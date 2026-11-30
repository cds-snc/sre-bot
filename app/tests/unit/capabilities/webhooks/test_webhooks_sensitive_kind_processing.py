"""Unit tests for a sensitive kind: nothing of its payload is posted, offered, consumed or kept.

Stub strategy: the processor of ``processor_fakes`` over the in-memory records fake. The secret
is one marker string in the payload; assertions look for it in every post and in the stored item.
"""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from capabilities.webhooks.api import Alert, EventContext, InboundEvent
from capabilities.webhooks.domain.inbox import ItemState, finished
from capabilities.webhooks.domain.kinds import resolve_kinds
from capabilities.webhooks.domain.messages import ChannelMessage, FallbackMessage
from capabilities.webhooks.store import inbox_table
from contracts.operations import OperationResult
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.unit.capabilities.webhooks.conftest import build_kind, kind_document
from tests.unit.capabilities.webhooks.processor_fakes import START, World, delivery, instance, world

pytestmark = pytest.mark.unit

SECRET = "s3cr3t-marker"
PAYLOAD: dict[str, Any] = {"source": "leak", "text": f"key {SECRET}"}


class Handler:
    handler_id = "leak.revoke"

    def __init__(self, *results: OperationResult[None]) -> None:
        self.results = list(results)
        self.texts: list[object] = []

    async def handle(self, event: InboundEvent, context: EventContext) -> OperationResult[None]:
        assert isinstance(event.data, Alert)
        self.texts.append(event.data.attributes["text"])
        return self.results.pop(0) if self.results else OperationResult.success()


def _kind(**changes: Any) -> dict[str, Any]:
    document = {
        "kind": "webhooks/sender-kinds",
        "version": 1,
        "id": "leak",
        "event": "alert",
        "sensitive": True,
        "handler": Handler.handler_id,
        "match": {"all": [{"path": "$.source", "op": "equals", "value": "leak"}]},
        "fields": {"text": {"path": "$.text"}},
        "templates": {
            "title": {"en-US": "A key leaked", "fr-FR": "Une clé a fuité"},
            "summary": {"en-US": "", "fr-FR": ""},
        },
    }
    document.update(changes)
    return document


def _world(handler: Handler, kind: dict[str, Any] | None = None, **arguments: Any) -> World:
    return world(
        instance_=instance(sender_kinds=("leak",)),
        kinds=[kind or _kind()],
        handlers={Handler.handler_id: handler},
        jitter=lambda: 0.0,
        **arguments,
    )


async def _ingest(made: World) -> None:
    await made.processor.ingest(made.instances.instances["ref-1"], delivery(document=PAYLOAD))


async def test_a_sensitive_event_reaches_only_its_handler() -> None:
    """No consumer receives it and none is asked for actions, even where the destination triages."""
    handler = Handler()
    made = _world(handler)

    await _ingest(made)

    assert handler.texts == [f"key {SECRET}"]
    assert made.consumer.consumed == []
    messages = [message for _, message in made.poster.posts]
    assert len(messages) == 2
    for message in messages:
        assert isinstance(message, ChannelMessage)
        assert message.actions == ()
        assert SECRET not in repr(message)


async def test_the_envelope_is_emptied_once_the_item_is_done() -> None:
    records = InMemoryRecordStore()
    made = _world(Handler(), records=records)

    await _ingest(made)

    item = await made.item()
    assert (item.state, item.envelope) == (ItemState.DONE, {})
    stored = records.get(inbox_table("inbox"), {"item_key": item.key})
    assert SECRET not in str(stored.data)


async def test_the_envelope_is_kept_while_the_item_can_be_retried_then_emptied() -> None:
    made = _world(Handler(OperationResult.transient_error("busy")))

    await _ingest(made)
    waiting = await made.item()
    assert (waiting.state, waiting.envelope) == (ItemState.RETRY, PAYLOAD)

    made.clock.now = START + timedelta(hours=1)
    await made.processor.sweep()
    done = await made.item()
    assert (done.state, done.envelope) == (ItemState.DONE, {})


async def test_a_dead_item_keeps_its_envelope_for_a_replay() -> None:
    made = _world(Handler(OperationResult.permanent_error("refused")))

    await _ingest(made)

    item = await made.item()
    assert (item.state, item.envelope) == (ItemState.DEAD, PAYLOAD)


async def test_a_failed_rendering_posts_no_body_and_keeps_the_envelope() -> None:
    kind = _kind(fields={"text": {"path": "$.text"}, "missing": {"path": "$.missing", "required": True}})
    made = _world(Handler(), kind)

    await _ingest(made)

    for _, message in made.poster.posts:
        assert isinstance(message, FallbackMessage)
        assert message.body == ""
    item = await made.item()
    assert (item.state, item.envelope) == (ItemState.RENDER_FAILED, PAYLOAD)


async def test_a_suppressed_sensitive_kind_is_emptied_too() -> None:
    kind = _kind(suppress=True, handler=None)
    del kind["templates"]
    made = _world(Handler(), kind)

    await _ingest(made)

    item = await made.item()
    assert (item.state, item.envelope) == (ItemState.DONE, {})


async def test_an_ordinary_kind_keeps_its_envelope() -> None:
    made = _world(Handler(), _kind(sensitive=False))

    await _ingest(made)

    assert (await made.item()).envelope == PAYLOAD


async def test_an_emptied_write_whose_response_was_lost_is_settled_by_a_read() -> None:
    """The SDK retried our own write: the guard is unmet, and the stored item is the one we wanted."""
    made = _world(Handler(OperationResult.transient_error("busy")))
    await _ingest(made)
    waiting = await made.item()
    emptied = finished(replace(waiting, envelope={}), ItemState.DONE)

    first = await made.inbox.replace(waiting, emptied)
    replayed = await made.inbox.replace(waiting, emptied)

    assert first.data == replayed.data == emptied


async def test_a_lost_guard_never_empties_the_envelope() -> None:
    made = _world(Handler(OperationResult.transient_error("busy")))
    await _ingest(made)
    waiting = await made.item()
    stale = replace(waiting, owner="someone-else")

    result = await made.inbox.replace(stale, finished(replace(stale, envelope={}), ItemState.DONE))

    assert result.data is None
    assert (await made.item()).envelope == PAYLOAD


def test_sensitive_kinds_are_tried_first_each_group_in_the_declared_order() -> None:
    """A reordered instance cannot have another kind post what a sensitive one would have kept."""
    catalogue = {
        "a": build_kind(kind_document(id="a")),
        "b": build_kind(kind_document(id="b")),
        "x": build_kind(_kind(id="x")),
        "y": build_kind(_kind(id="y")),
    }

    resolved, skipped = resolve_kinds(instance(sender_kinds=("b", "y", "a", "x")), catalogue, max_kinds=20)

    assert [kind.id for kind in resolved] == ["y", "x", "b", "a"]
    assert skipped == ()


def test_the_kinds_per_instance_cap_never_drops_a_sensitive_kind_for_an_ordinary_one() -> None:
    catalogue = {"a": build_kind(kind_document(id="a")), "x": build_kind(_kind(id="x"))}

    resolved, skipped = resolve_kinds(instance(sender_kinds=("a", "x")), catalogue, max_kinds=1)

    assert ([kind.id for kind in resolved], skipped) == (["x"], ("a",))


@pytest.mark.parametrize(
    "changes",
    [
        {"templates": {"title": {"en-US": "{{ fields.text }}", "fr-FR": "x"}, "summary": {"en-US": "", "fr-FR": ""}}},
        {
            "templates": {
                "title": {"en-US": "x", "fr-FR": "x"},
                "summary": {"en-US": "", "fr-FR": ""},
                "details": "{{ fields.text }}",
            }
        },
        {"alert": {"dedup_key": "{{ fields.text }}"}},
        {
            "fields": {"text": {"path": "$.text", "type": "url"}},
            "links": [{"field": "text", "label": {"en-US": "x", "fr-FR": "x"}}],
        },
        {
            "links": [
                {
                    "url": "https://example.com/{{ fields.text }}",
                    "allowed_hosts": ["example.com"],
                    "label": {"en-US": "x", "fr-FR": "x"},
                }
            ]
        },
    ],
    ids=["title", "details", "alert value", "field link", "url link"],
)
def test_a_sensitive_kind_whose_wording_names_a_field_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        build_kind(_kind(**changes))
