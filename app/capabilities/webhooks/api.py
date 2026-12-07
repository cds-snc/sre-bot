"""Public surface of the Webhooks capability: its domain types.

Features import this module only (decisions/plugin-architecture.md). A feature consumes
events through the capability's extension point (``hookspecs.py``): it returns its
``EventConsumer`` and ``EventHandler`` values from the hooks there.

``observe_delivery`` and ``DeliveryShape`` are transitional: the legacy webhook route calls them to
record what a delivery showed (decisions/migration.md rule 1). No adopter consumes them.
TODO(TASK-37.5): delete both exports with the legacy route.
"""

from capabilities.webhooks.domain.events import (
    Alert,
    AlertStatus,
    EventType,
    FieldValue,
    InboundEvent,
    Link,
    Notification,
    Severity,
    SlackPassthrough,
)
from capabilities.webhooks.domain.extensions import EventAction, EventConsumer, EventContext, EventHandler, StepLog
from capabilities.webhooks.domain.kinds import AuthTier, Destination, Owner, SenderKind, WebhookInstance
from capabilities.webhooks.domain.observation import DeliveryShape
from capabilities.webhooks.service import observe_delivery

__all__ = [
    "Alert",
    "AlertStatus",
    "AuthTier",
    "DeliveryShape",
    "Destination",
    "EventAction",
    "EventConsumer",
    "EventContext",
    "EventHandler",
    "EventType",
    "FieldValue",
    "InboundEvent",
    "Link",
    "Notification",
    "Owner",
    "SenderKind",
    "Severity",
    "SlackPassthrough",
    "StepLog",
    "WebhookInstance",
    "observe_delivery",
]
