"""Slack-specific behaviour of SlackIncidentConversation's message writes for the incident card.

The adapter runs over the ``stub_slack`` Web clients; the assertions read the
calls Slack received, because the request shape is the adapter's contract with
Slack: a reply carries ``thread_ts``, a tag is message metadata (an event type and
a flat payload), an edit is ``chat.update`` on the write handle, and the lookup
reads history with metadata and keeps only the bot's own messages (``auth.test``'s
``bot_id``). Pin refusals Slack names but does not classify are reported, never
raised, so a failed pin never fails the caller.
"""

from collections.abc import Callable
from typing import Any

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.slack import SlackIncidentConversation
from features.incident.core.api import ConversationReference, MessageReference, MessageTag
from integrations.slack.settings import get_slack_settings

pytestmark = pytest.mark.unit

TENANT = "T0SLACK"
OPEN = ConversationReference(system=WorkplaceSystem.SLACK, tenant=TENANT, vendor_id="C0OPEN")
TAG = MessageTag(kind="incident_card", incident_id="inc-1")
CARD = MessageReference(system=WorkplaceSystem.SLACK, tenant=TENANT, conversation_id="C0OPEN", message_id="1700000000.000001")


@pytest.fixture
def stub(stub_slack: Callable[..., Any]) -> Any:
    return stub_slack(page_size=2)


@pytest.fixture
def adapter(stub: Any) -> SlackIncidentConversation:
    return SlackIncidentConversation(stub.reads, stub.writes, tenant=TENANT)


async def test_a_reply_names_its_thread(stub: Any, adapter: SlackIncidentConversation) -> None:
    await adapter.post(OPEN, "Status: Ongoing", thread=CARD)

    stub.writes.chat_postMessage.assert_awaited_once_with(channel="C0OPEN", text="Status: Ongoing", thread_ts=CARD.message_id)


async def test_a_tag_is_message_metadata_with_a_flat_payload(stub: Any, adapter: SlackIncidentConversation) -> None:
    await adapter.post(OPEN, "card", tag=TAG)

    stub.writes.chat_postMessage.assert_awaited_once_with(
        channel="C0OPEN", text="card", metadata={"event_type": "incident_card", "event_payload": {"incident_id": "inc-1"}}
    )


async def test_an_edit_replaces_the_text_and_blocks_on_the_write_handle(stub: Any, adapter: SlackIncidentConversation) -> None:
    await adapter.post(OPEN, "card")

    await adapter.update(CARD, "card v2", blocks=({"type": "divider"},))

    stub.writes.chat_update.assert_awaited_once_with(
        channel="C0OPEN", ts=CARD.message_id, text="card v2", blocks=[{"type": "divider"}]
    )
    stub.reads.chat_update.assert_not_called()


async def test_a_pin_names_the_message(stub: Any, adapter: SlackIncidentConversation) -> None:
    await adapter.post(OPEN, "card")

    await adapter.pin(CARD)

    stub.writes.pins_add.assert_awaited_once_with(channel="C0OPEN", timestamp=CARD.message_id)


async def test_the_lookup_reads_history_with_metadata_and_skips_another_apps_message(
    stub: Any, adapter: SlackIncidentConversation
) -> None:
    """Any app can post the same event type; only the bot's own message counts."""
    await adapter.post(OPEN, "card", tag=TAG)
    stub.messages["C0OPEN"][0]["bot_id"] = "B0OTHERAPP"

    found = await adapter.find_own_message(OPEN, TAG, max_messages=10)

    assert found.data is None
    assert stub.reads.conversations_history.await_args.kwargs["include_all_metadata"] is True
    stub.reads.auth_test.assert_awaited_once()


@pytest.mark.parametrize("code", ["too_many_pins", "not_pinnable"])
async def test_a_pin_slack_refuses_is_reported_with_its_code(stub: Any, adapter: SlackIncidentConversation, code: str) -> None:
    stub.writes.pins_add.side_effect = stub.error(code)

    pinned = await adapter.pin(CARD)

    assert pinned.status is OperationStatus.PERMANENT_ERROR
    assert pinned.error_code == code


async def test_a_pin_without_the_scope_is_unauthorized(stub: Any, adapter: SlackIncidentConversation) -> None:
    """Until pins:write is granted the pin fails as a classified result, so the caller logs it and goes on."""
    stub.writes.pins_add.side_effect = stub.error("missing_scope")

    pinned = await adapter.pin(CARD)

    assert pinned.status is OperationStatus.UNAUTHORIZED


@pytest.mark.parametrize("code", ["cant_update_message", "edit_window_closed"])
async def test_an_edit_slack_refuses_is_reported_with_its_code(stub: Any, adapter: SlackIncidentConversation, code: str) -> None:
    stub.writes.chat_update.side_effect = stub.error(code)

    updated = await adapter.update(CARD, "card")

    assert updated.status is OperationStatus.PERMANENT_ERROR
    assert updated.error_code == code


def test_a_frozen_or_archived_conversation_is_classified_not_writable() -> None:
    """chat.update answers is_inactive where chat.postMessage answers is_archived."""
    assert "is_inactive" in get_slack_settings().not_writable_errors


async def test_an_identity_without_a_bot_id_is_an_invalid_response_not_a_miss(
    stub: Any, adapter: SlackIncidentConversation
) -> None:
    """A miss would let the caller post a second card; an unknown identity must fail instead."""
    await adapter.post(OPEN, "card", tag=TAG)
    stub.reads.auth_test.side_effect = None
    stub.reads.auth_test.return_value = {"ok": True, "user_id": "U0BOTUSER"}

    found = await adapter.find_own_message(OPEN, TAG, max_messages=10)

    assert found.status is OperationStatus.PERMANENT_ERROR
    assert found.error_code == ErrorCode.INVALID_RESPONSE
    stub.reads.conversations_history.assert_not_called()
