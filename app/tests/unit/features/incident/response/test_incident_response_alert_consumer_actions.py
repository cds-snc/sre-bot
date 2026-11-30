"""Unit tests for the alert consumer the incident feature contributes to the webhooks capability.

The real catalogue is loaded; assertions cover what the capability checks and posts: the event
types, the namespaced action ids, the value and the labels per language.
"""

from datetime import UTC, datetime

import pytest

from capabilities.webhooks.api import Alert, EventConsumer, EventType, InboundEvent
from contracts.languages import MultilingualText
from features.incident.response import plugin

pytestmark = pytest.mark.unit


def _event() -> InboundEvent:
    text = MultilingualText((("en-US", "Down"),))
    return InboundEvent(
        id="m-1",
        source="ref-1",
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

    assert [(action.action_id, action.value) for action in actions] == [
        ("incident.response.alert_call", "ref-1:m-1"),
        ("incident.response.alert_ignore", "ref-1:m-1"),
    ]
    assert actions[0].label.parts == (("en-US", "🎉 Call incident"), ("fr-FR", "🎉 Déclarer un incident"))
    assert actions[1].label.parts == (
        ("en-US", "🙈 Acknowledge and ignore"),
        ("fr-FR", "🙈 Prendre connaissance et ignorer"),
    )
