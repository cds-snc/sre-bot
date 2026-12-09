"""Public surface of the Webhooks capability: its domain types.

Features import this module only (decisions/plugin-architecture.md). A feature consumes
events through the capability's extension point (``hookspecs.py``): it returns its
``EventConsumer`` and ``EventHandler`` values from the hooks there.

``observe_delivery`` and ``DeliveryShape`` are transitional: the legacy webhook route calls them to
record what a delivery showed (decisions/migration.md rule 1). No adopter consumes them.
TODO(TASK-37.5): delete both exports with the legacy route.

``STATE_ATTRIBUTE``, ``REVISION_ATTRIBUTE`` and ``InstanceState`` name the stored instance attributes the
legacy webhook readers and toggle use (decisions/webhooks.md Migration).
TODO(TASK-37.6.2): drop them from this surface once the legacy admin and route are deleted.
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
from capabilities.webhooks.domain.kinds import (
    REVISION_ATTRIBUTE,
    STATE_ATTRIBUTE,
    AuthTier,
    Destination,
    InstanceState,
    Owner,
    SenderKind,
    WebhookInstance,
)
from capabilities.webhooks.domain.observation import DeliveryShape
from capabilities.webhooks.service import observe_delivery

__all__ = [
    "REVISION_ATTRIBUTE",
    "STATE_ATTRIBUTE",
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
    "InstanceState",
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
