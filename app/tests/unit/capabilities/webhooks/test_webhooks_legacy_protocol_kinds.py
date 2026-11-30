"""Sender kinds on the unsigned legacy_slack_json protocol, through the processor.

The real inbox store runs over an in-memory record store and the poster records what it is
asked to post: a listed kind is tried first, no match is the passthrough, and a kind that
names a handler never runs, because a secret-URL sender must not start one.
"""

from typing import Any

import pytest

from capabilities.webhooks.domain.events import InboundEvent
from capabilities.webhooks.domain.extensions import EventContext
from capabilities.webhooks.domain.inbox import ItemState
from capabilities.webhooks.domain.messages import ChannelMessage, PassthroughMessage
from capabilities.webhooks.service import IngestOutcome
from contracts.operations import OperationResult
from tests.unit.capabilities.webhooks.conftest import kind_document, payload
from tests.unit.capabilities.webhooks.processor_fakes import World, delivery, instance, world

pytestmark = pytest.mark.unit


def _world(*kinds: str) -> World:
    return world(instance_=instance(protocol="legacy_slack_json", sender_kinds=kinds))


async def _ingest(made: World, document: Any) -> list[Any]:
    outcome = await made.processor.ingest(made.instances.instances["ref-1"], delivery(document=document))
    assert outcome is IngestOutcome.PERSISTED
    return [message for _, message in made.poster.posts]


async def test_a_listed_kind_that_matches_is_posted_as_its_event() -> None:
    made = _world("budget-alert")

    messages = await _ingest(made, payload())

    assert all(isinstance(message, ChannelMessage) for message in messages) and len(messages) == 2
    assert len(made.consumer.consumed) == 1
    assert (await made.item()).state is ItemState.DONE


@pytest.mark.parametrize("kinds", [(), ("budget-alert",), ("no-such-kind",)])
async def test_no_match_is_the_passthrough(kinds: tuple[str, ...]) -> None:
    made = _world(*kinds)

    messages = await _ingest(made, {"text": "deployed"})

    assert messages == [PassthroughMessage({"text": "deployed"})] * 2
    assert made.consumer.consumed == []
    assert (await made.item()).state is ItemState.DONE


class _Handler:
    handler_id = "leak.revoke"

    def __init__(self) -> None:
        self.events: list[InboundEvent] = []

    async def handle(self, event: InboundEvent, context: EventContext) -> OperationResult[None]:
        self.events.append(event)
        return OperationResult.success()


@pytest.mark.parametrize(("protocol", "calls"), [("legacy_slack_json", 0), ("aws_sns", 1)])
async def test_a_kind_that_names_a_handler_runs_on_a_signed_protocol_only(protocol: str, calls: int) -> None:
    handler = _Handler()
    made = world(
        instance_=instance(protocol=protocol, sender_kinds=("leak",)),
        kinds=[kind_document(id="leak", handler="leak.revoke")],
        handlers={"leak.revoke": handler},
    )

    messages = await _ingest(made, payload())

    assert len(handler.events) == calls
    assert all(isinstance(message, PassthroughMessage) for message in messages) is (calls == 0)


async def test_a_suppressed_kind_posts_nothing() -> None:
    quiet = kind_document(id="quiet", templates=None, links=None, alert=None, suppress=True)
    made = world(instance_=instance(protocol="legacy_slack_json", sender_kinds=("quiet",)), kinds=[quiet])

    assert await _ingest(made, payload()) == []
    assert (await made.item()).state is ItemState.DONE
