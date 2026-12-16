"""One behaviour suite for the message writes the incident card needs, on the Slack adapter and the in-memory fake.

A message the bot keeps current is posted once, tagged so the bot can find its
own message again after an uncertain post, replied to in its thread, edited in
place and pinned. Each test runs against the Slack adapter over the ``stub_slack``
Web clients and against the fake seeded with the same conversations, so a
consumer tested on the fake sees the adapter's rules: an edit of a message the
conversation does not hold is NOT_FOUND (the card was deleted), an edit or a pin
in an archived conversation is CONVERSATION_NOT_WRITABLE, a second pin is a
success, and another system's reference is unsupported without a call.
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation
from features.incident.core.adapters.slack import SlackIncidentConversation
from features.incident.core.api import ConversationReference, IncidentConversation, MessageReference, MessageTag

pytestmark = pytest.mark.unit

TENANT = "T0SLACK"
OPEN = ConversationReference(system=WorkplaceSystem.SLACK, tenant=TENANT, vendor_id="C0OPEN")
ARCHIVED = ConversationReference(system=WorkplaceSystem.SLACK, tenant=TENANT, vendor_id="C0ARCHIVED")
GOOGLE = ConversationReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="spaces/AAA")
CARD_TAG = MessageTag(kind="incident_card", incident_id="inc-1")
LOOKUP_BOUND = 50


@pytest.fixture(params=["slack", "in_memory"])
def conversations(request: pytest.FixtureRequest, stub_slack: Callable[..., Any]) -> IncidentConversation:
    if request.param == "slack":
        stub = stub_slack(
            {"C0OPEN": {"is_archived": False, "is_member": True}, "C0ARCHIVED": {"is_archived": True, "is_member": True}},
            page_size=2,
        )
        return SlackIncidentConversation(stub.reads, stub.writes, tenant=TENANT)
    return InMemoryIncidentConversation(tenant=TENANT, open_ids=["C0OPEN"], archived_ids=["C0ARCHIVED"])


async def _posted(conversations: IncidentConversation, text: str = "card", **kwargs: Any) -> MessageReference:
    posted = await conversations.post(OPEN, text, **kwargs)
    assert posted.data is not None
    return posted.data


async def test_a_reply_in_a_thread_is_a_message_of_its_own(conversations: IncidentConversation) -> None:
    card = await _posted(conversations)

    reply = await conversations.post(OPEN, "Status: Ongoing", thread=card)

    assert reply.is_success
    assert reply.data is not None
    assert reply.data.conversation_id == "C0OPEN"
    assert reply.data.message_id != card.message_id


async def test_a_thread_in_another_conversation_is_refused_before_any_call(conversations: IncidentConversation) -> None:
    card = await _posted(conversations)

    with pytest.raises(ValueError, match="thread"):
        await conversations.post(OPEN, "Status", thread=replace(card, conversation_id="C0ELSEWHERE"))


async def test_the_bots_own_tagged_message_is_found_again(conversations: IncidentConversation) -> None:
    """After an uncertain post the caller finds the card it may already have posted, among later messages."""
    card = await _posted(conversations, tag=CARD_TAG)
    await _posted(conversations, "a notice")
    await _posted(conversations, "another card", tag=MessageTag(kind="incident_card", incident_id="inc-2"))

    found = await conversations.find_own_message(OPEN, CARD_TAG, max_messages=LOOKUP_BOUND)

    assert found.is_success
    assert found.data == card


async def test_no_tagged_message_is_none(conversations: IncidentConversation) -> None:
    await _posted(conversations, "untagged")

    found = await conversations.find_own_message(OPEN, CARD_TAG, max_messages=LOOKUP_BOUND)

    assert found.is_success
    assert found.data is None


async def test_the_lookup_reads_no_further_than_its_bound(conversations: IncidentConversation) -> None:
    await _posted(conversations, tag=CARD_TAG)
    for number in range(3):
        await _posted(conversations, f"notice {number}")

    found = await conversations.find_own_message(OPEN, CARD_TAG, max_messages=3)

    assert found.is_success
    assert found.data is None


async def test_a_message_is_edited_in_place(conversations: IncidentConversation) -> None:
    card = await _posted(conversations)

    updated = await conversations.update(card, "card, Status: Resolved", blocks=({"type": "divider"},))

    assert updated.is_success
    assert updated.data == card


async def test_an_edit_of_a_message_that_is_gone_is_not_found(conversations: IncidentConversation) -> None:
    gone = MessageReference(system=WorkplaceSystem.SLACK, tenant=TENANT, conversation_id="C0OPEN", message_id="1.999999")

    updated = await conversations.update(gone, "card")

    assert updated.status is OperationStatus.NOT_FOUND


async def test_an_edit_in_an_archived_conversation_is_not_writable(conversations: IncidentConversation) -> None:
    message = MessageReference(system=WorkplaceSystem.SLACK, tenant=TENANT, conversation_id="C0ARCHIVED", message_id="1.1")

    updated = await conversations.update(message, "card")

    assert updated.error_code == ErrorCode.CONVERSATION_NOT_WRITABLE


async def test_a_message_is_pinned_and_a_second_pin_succeeds(conversations: IncidentConversation) -> None:
    card = await _posted(conversations)

    assert (await conversations.pin(card)).is_success
    assert (await conversations.pin(card)).is_success


async def test_a_pin_of_a_message_that_is_gone_is_not_found(conversations: IncidentConversation) -> None:
    gone = MessageReference(system=WorkplaceSystem.SLACK, tenant=TENANT, conversation_id="C0OPEN", message_id="1.999999")

    assert (await conversations.pin(gone)).status is OperationStatus.NOT_FOUND


async def test_another_systems_message_is_unsupported(conversations: IncidentConversation) -> None:
    message = MessageReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", conversation_id="spaces/AAA", message_id="m1")

    results = [
        await conversations.update(message, "card"),
        await conversations.pin(message),
        await conversations.find_own_message(GOOGLE, CARD_TAG, max_messages=LOOKUP_BOUND),
    ]

    assert [result.error_code for result in results] == [ErrorCode.UNSUPPORTED_OPERATION] * 3


@pytest.mark.parametrize("kind", ["incident.card", "incident card", ""], ids=["period", "space", "blank"])
def test_a_tag_kind_is_letters_digits_underscores_and_hyphens(kind: str) -> None:
    """Slack refuses other characters in a metadata event type; the tag refuses them first."""
    with pytest.raises(ValueError, match="kind"):
        MessageTag(kind=kind, incident_id="inc-1")
