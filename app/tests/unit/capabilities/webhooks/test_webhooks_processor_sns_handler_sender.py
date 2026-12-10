"""Unit tests for the sender floor on handlers: a handler acts only on an SNS message from a listed account.

decisions/security.md Webhooks: a handler that acts on a message's content requires a listed
account in either mode. In report_only the protocol delivers a notification from an unlisted
account, so the processor checks the ``TopicArn`` again before it calls a kind's handler, while the
instance's ``topic_arns`` is empty; a set ``topic_arns`` already vouched for the topic at decode.

Stub strategy: the processor of ``processor_fakes`` over the in-memory records fake, a recording
handler on a sensitive kind, and the [webhooks] slice installed from temporary files with one listed
account. Assertions read the handler's calls, the posted messages (the sensitive body never posted)
and the logged skip, which names the handler and never the topic.
"""

from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.webhooks.api import EventContext, InboundEvent
from capabilities.webhooks.domain.inbox import ItemState
from contracts.operations import OperationResult
from tests.unit.capabilities.webhooks.conftest import install_webhooks_files
from tests.unit.capabilities.webhooks.processor_fakes import World, delivery, instance, world

pytestmark = pytest.mark.unit

LISTED = "1" * 12
UNLISTED = "2" * 12
SECRET = "s3cr3t-marker"
HANDLER_ID = "leak.revoke"


def _topic(account: str) -> str:
    return f"arn:aws:sns:ca-central-1:{account}:leaks"


class Handler:
    handler_id = HANDLER_ID

    def __init__(self) -> None:
        self.calls = 0

    async def handle(self, event: InboundEvent, context: EventContext) -> OperationResult[None]:
        self.calls += 1
        return OperationResult.success()


KIND: dict[str, Any] = {
    "kind": "webhooks/sender-kinds",
    "version": 1,
    "id": "leak",
    "event": "alert",
    "sensitive": True,
    "handler": HANDLER_ID,
    "match": {"all": [{"path": "$.Message.source", "op": "equals", "value": "leak"}]},
    "fields": {"text": {"path": "$.Message.text"}},
    "templates": {
        "title": {"en-US": "A key leaked", "fr-FR": "Une clé a fuité"},
        "summary": {"en-US": "", "fr-FR": ""},
    },
}


def _world(tmp_path: Path, handler: Handler, mode: str, topic_arns: tuple[str, ...] = ()) -> World:
    install_webhooks_files(tmp_path, base=f'[webhooks]\nsns_sender_accounts = ["{LISTED}"]\nsns_sender_account_mode = "{mode}"\n')
    return world(
        instance_=instance(sender_kinds=("leak",), topic_arns=topic_arns),
        kinds=[KIND],
        handlers={HANDLER_ID: handler},
        jitter=lambda: 0.0,
    )


def _document(account: str) -> dict[str, Any]:
    return {"Type": "Notification", "TopicArn": _topic(account), "Message": {"source": "leak", "text": f"key {SECRET}"}}


async def _ingest(made: World, account: str) -> None:
    await made.processor.ingest(made.instances.instances["ref-1"], delivery(document=_document(account)))


async def test_a_handler_never_runs_for_an_unlisted_account_in_report_only(tmp_path: Path) -> None:
    """The event is delivered without its body, the item finishes, and the skip is logged without the topic."""
    handler = Handler()
    made = _world(tmp_path, handler, "report_only")

    with capture_logs() as logs:
        await _ingest(made, UNLISTED)

    assert handler.calls == 0
    assert made.poster.posts
    assert all(SECRET not in repr(message) for _, message in made.poster.posts)
    assert (await made.item()).state is ItemState.DONE
    [skip] = [entry for entry in logs if entry["event"] == "webhook_handler_skipped"]
    assert (skip["handler"], skip["reason"], skip["instance_ref"]) == (HANDLER_ID, "sender_unlisted", "ref-1")
    assert _topic(UNLISTED) not in {str(value) for value in skip.values()}


@pytest.mark.parametrize("mode", ["report_only", "enforce"])
async def test_a_handler_runs_for_a_listed_account(tmp_path: Path, mode: str) -> None:
    handler = Handler()
    made = _world(tmp_path, handler, mode)

    await _ingest(made, LISTED)

    assert handler.calls == 1


async def test_a_topic_on_the_instance_allowlist_runs_the_handler_whatever_its_account(tmp_path: Path) -> None:
    """The protocol vouched for the topic at decode; the account list is only the fallback."""
    handler = Handler()
    made = _world(tmp_path, handler, "report_only", topic_arns=(_topic(UNLISTED),))

    await _ingest(made, UNLISTED)

    assert handler.calls == 1


async def test_an_event_without_a_topic_runs_no_handler(tmp_path: Path) -> None:
    handler = Handler()
    made = _world(tmp_path, handler, "report_only")
    document = _document(LISTED)
    del document["TopicArn"]

    await made.processor.ingest(made.instances.instances["ref-1"], delivery(document=document))

    assert handler.calls == 0
