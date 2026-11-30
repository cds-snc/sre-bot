"""Unit tests for the alert consumer the incident feature contributes to the webhooks capability.

The real catalogue is loaded; assertions cover what the capability checks and posts: the event
types, the namespaced action ids, the value and the labels per language.
"""

import json
from datetime import UTC, datetime

import pytest

from capabilities.webhooks.api import Alert, EventConsumer, EventType, InboundEvent
from contracts.languages import MultilingualText
from features.incident.response import plugin

pytestmark = pytest.mark.unit


def _event(event_id: str = "m-1", source: str = "ref-1") -> InboundEvent:
    text = MultilingualText((("en-US", "Down"),))
    return InboundEvent(
        id=event_id,
        source=source,
        type=EventType.ALERT,
        time=datetime(2026, 11, 30, tzinfo=UTC),
        data=Alert(title=text, summary=text),
    )


def test_the_plugin_contributes_one_alert_consumer() -> None:
    (consumer,) = plugin.register_webhook_consumers()

    assert isinstance(consumer, EventConsumer)
    assert consumer.event_types == frozenset({EventType.ALERT})


def test_the_actions_are_namespaced_and_name_the_inbox_item() -> None:
    (consumer,) = plugin.register_webhook_consumers()

    actions = consumer.actions(_event(), ("en-US", "fr-FR"))

    assert [(action.action_id, json.loads(action.value)) for action in actions] == [
        ("incident.response.alert_call", {"instance_ref": "ref-1", "delivery_id": "m-1"}),
        ("incident.response.alert_ignore", {"instance_ref": "ref-1", "delivery_id": "m-1"}),
    ]
    assert actions[0].label.parts == (("en-US", "🎉 Call incident"), ("fr-FR", "🎉 Déclarer un incident"))
    assert actions[1].label.parts == (
        ("en-US", "🙈 Acknowledge and ignore"),
        ("fr-FR", "🙈 Prendre connaissance et ignorer"),
    )


@pytest.mark.parametrize(
    ("source", "event_id"),
    [("ref-1", "a:b:c"), ("ref:1", "m-1"), ("ref-1", 'say "hi" {}, \\ end'), ("ref-1", "~" * 255), ("ref-1", '"' * 255)],
)
def test_the_value_gives_back_both_ids_whatever_the_sender_put_in_the_delivery_id(source: str, event_id: str) -> None:
    """Delivery ids are the sender's printable ASCII, so separators and quotes may appear; 2000 is Slack's value limit."""
    (consumer,) = plugin.register_webhook_consumers()

    for action in consumer.actions(_event(event_id, source), ("en-US",)):
        assert json.loads(action.value) == {"instance_ref": source, "delivery_id": event_id}
        assert len(action.value) <= 2000
