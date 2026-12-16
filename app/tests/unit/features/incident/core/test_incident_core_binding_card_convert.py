"""Behavior tests for the incident card's reference on a binding and its stored form.

A binding may name the card the bot posted in its conversation: a
``MessageReference`` in that same conversation, stored as the map attribute
``card`` beside the binding's own attributes. The card is a projection the bot can
post again, so a stored card map that cannot be read is logged and read as no
card, never as an unreadable binding: the binding still routes commands. The
pure conversion functions are called directly; the log line is captured with
structlog's testing helper.
"""

from dataclasses import replace
from typing import Any

import pytest
from structlog.testing import capture_logs

from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.binding_items import binding_item, parse_binding_item
from features.incident.core.domain import MessageReference
from tests.factories.incident import SLACK_TENANT, binding_on

pytestmark = pytest.mark.unit

CHANNEL = "C0INCIDENT"
CARD = MessageReference(
    system=WorkplaceSystem.SLACK, tenant=SLACK_TENANT, conversation_id=CHANNEL, message_id="1700000000.000001"
)


def test_a_card_is_stored_as_a_map_beside_the_binding_and_read_back() -> None:
    binding = replace(binding_on(CHANNEL, "inc-1"), card=CARD)

    item = binding_item(binding)

    assert item["card"] == {
        "system": "slack",
        "tenant": SLACK_TENANT,
        "conversation_id": CHANNEL,
        "message_id": "1700000000.000001",
    }
    assert parse_binding_item(item) == binding


def test_a_card_link_is_kept_as_a_hint() -> None:
    binding = replace(binding_on(CHANNEL, "inc-1"), card=replace(CARD, url="https://slack.example/p1"))

    assert parse_binding_item(binding_item(binding)).card == binding.card


def test_a_binding_without_a_card_stores_no_card_attribute_and_reads_as_none() -> None:
    """Every binding written before the card exists has no ``card`` attribute."""
    item = binding_item(binding_on(CHANNEL, "inc-1"))

    assert "card" not in item
    assert parse_binding_item(item).card is None


@pytest.mark.parametrize(
    "card",
    [
        "1700000000.000001",
        {"system": "slack", "tenant": SLACK_TENANT, "conversation_id": CHANNEL},
        {"system": "teamz", "tenant": SLACK_TENANT, "conversation_id": CHANNEL, "message_id": "1"},
        {"system": "slack", "tenant": SLACK_TENANT, "conversation_id": "C0ELSEWHERE", "message_id": "1"},
        {"system": "slack", "tenant": "T0OTHER", "conversation_id": CHANNEL, "message_id": "1"},
        {"system": "slack", "tenant": SLACK_TENANT, "conversation_id": CHANNEL, "message_id": "1", "url": 7},
    ],
    ids=["not_a_map", "no_message_id", "unknown_system", "other_conversation", "other_tenant", "url_not_text"],
)
def test_a_card_map_that_cannot_be_read_is_logged_and_read_as_no_card(card: Any) -> None:
    """The binding stays readable, so commands still find the incident; the card is posted again later."""
    item = binding_item(binding_on(CHANNEL, "inc-1")) | {"card": card}

    with capture_logs() as logs:
        binding = parse_binding_item(item)

    assert binding.card is None
    assert binding.vendor_id == CHANNEL
    assert [entry["event"] for entry in logs] == ["incident_binding_card_unreadable"]
    assert logs[0]["incident_id"] == "inc-1"


def test_a_binding_refuses_a_card_posted_in_another_conversation() -> None:
    elsewhere = replace(CARD, conversation_id="C0ELSEWHERE")

    with pytest.raises(ValueError, match="card"):
        replace(binding_on(CHANNEL, "inc-1"), card=elsewhere)


@pytest.mark.parametrize(
    "card",
    [replace(CARD, tenant="T0OTHER"), replace(CARD, system=WorkplaceSystem.GOOGLE)],
    ids=["other_tenant", "other_system"],
)
def test_a_binding_refuses_a_card_of_another_system_or_tenant(card: MessageReference) -> None:
    with pytest.raises(ValueError, match="card"):
        replace(binding_on(CHANNEL, "inc-1"), card=card)
