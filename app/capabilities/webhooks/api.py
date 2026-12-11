"""Public surface of the Webhooks capability: its domain types.

Features import this module only (decisions/plugin-architecture.md). A feature consumes
events through the capability's extension point (``hookspecs.py``): it returns its
``EventConsumer`` and ``EventHandler`` values from the hooks there.

``observe_delivery`` and ``DeliveryShape`` are transitional: the legacy webhook route calls them to
record what a delivery showed (decisions/migration.md rule 1). No adopter consumes them.
The SNS sender-account floor (``check_sns_sender``, ``SnsSenderCheck``, ``SenderVerdict``,
``sns_sender_listed``, ``sns_confirmation_url_allowed``, ``sns_fetch_timeout_seconds``,
``forget_reported_sns_senders``) and the
subscription audit record (``record_sns_subscription``, ``SnsSubscriptionChange``) are transitional too:
the legacy route applies the floor and records each subscription change (decisions/security.md Webhooks).
TODO(TASK-37.5): delete these exports with the legacy route.

``STATE_ATTRIBUTE``, ``REVISION_ATTRIBUTE`` and ``InstanceState`` name the stored instance attributes the
legacy webhook readers and toggle use (decisions/webhooks.md Migration); the legacy admin exports
(``new_legacy_webhook``, ``WebhookCreation``, ``WebhookToggle``, ``toggle_action``,
``record_legacy_admin_change``, ``CREATE_ACTION``) decide what the legacy create and toggle write and record.
TODO(TASK-37.6.2): drop them from this surface once the legacy admin and route are deleted.
"""

from capabilities.webhooks.domain.admin import CREATE_ACTION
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
from capabilities.webhooks.domain.legacy_admin import (
    WebhookCreation,
    WebhookToggle,
    new_legacy_webhook,
    toggle_action,
)
from capabilities.webhooks.domain.observation import DeliveryShape
from capabilities.webhooks.domain.sns_senders import SenderVerdict
from capabilities.webhooks.service import (
    SnsSenderCheck,
    SnsSubscriptionChange,
    check_sns_sender,
    forget_reported_sns_senders,
    observe_delivery,
    record_legacy_admin_change,
    record_sns_subscription,
    sns_confirmation_url_allowed,
    sns_fetch_timeout_seconds,
    sns_sender_listed,
)

__all__ = [
    "CREATE_ACTION",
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
    "SenderVerdict",
    "SlackPassthrough",
    "SnsSenderCheck",
    "SnsSubscriptionChange",
    "StepLog",
    "WebhookCreation",
    "WebhookInstance",
    "WebhookToggle",
    "check_sns_sender",
    "forget_reported_sns_senders",
    "observe_delivery",
    "new_legacy_webhook",
    "record_legacy_admin_change",
    "record_sns_subscription",
    "toggle_action",
    "sns_confirmation_url_allowed",
    "sns_fetch_timeout_seconds",
    "sns_sender_listed",
]
