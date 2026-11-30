"""The incident feature's consumer of webhook alerts: the triage actions on a posted alert.

Registered through the webhooks capability's extension point (decisions/webhooks.md 5a). The
actions' value names the inbox item (``instance_ref`` and delivery id), never a URL token or
alert text. TODO(TASK-37.4.3): listen for the two action ids when instances move to the pipeline.
"""

from collections.abc import Sequence

from capabilities.webhooks.api import EventAction, EventContext, EventType, InboundEvent
from contracts.languages import MultilingualText
from features.incident.core.api import translate as t

CALL_ACTION_ID = "incident.response.alert_call"
IGNORE_ACTION_ID = "incident.response.alert_ignore"
_LABEL_KEYS = {
    CALL_ACTION_ID: "incident_response.alert.action.call",
    IGNORE_ACTION_ID: "incident_response.alert.action.ignore",
}


def _label(key: str, languages: Sequence[str]) -> MultilingualText:
    return MultilingualText.of(languages, lambda language: t(key, language, key))


class AlertTriageConsumer:
    """Offers "call incident" and "ignore" on an alert; the post itself is the webhooks poster's."""

    @property
    def event_types(self) -> frozenset[EventType]:
        """Alerts only."""
        return frozenset({EventType.ALERT})

    def actions(self, event: InboundEvent, languages: Sequence[str]) -> tuple[EventAction, ...]:
        """The two triage actions, worded in ``languages``."""
        value = f"{event.source}:{event.id}"
        return tuple(EventAction(action_id, value, _label(key, languages)) for action_id, key in _LABEL_KEYS.items())

    async def consume(self, event: InboundEvent, context: EventContext) -> None:
        """Nothing to do on arrival: an incident starts from a person's click."""
