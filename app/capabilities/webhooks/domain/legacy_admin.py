"""What the legacy Slack webhook admin's create and toggle write and record; pure.

The legacy ``/sre webhooks`` create and toggle keep their storage calls in ``modules/slack``; what
they write and what they record is decided here: a new record carries the instance shape the
upgrade job writes, so it has a reference from birth, and each create, enable and disable is an
audit record by the Slack user on the chat surface (decisions/observability.md Audit records,
decisions/webhooks.md Migration). Slack payloads are read as plain mappings; no Slack SDK is used.
The service records them (``record_legacy_admin_change``).
TODO(TASK-37.6.2): delete with the legacy admin, which the Slack binding over WebhookAdmin replaces.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from capabilities.audit.api import AuditCaller, AuditEvent, AuditOutcome, AuditSurface, AuditTarget
from capabilities.webhooks.domain.admin import DISABLE_ACTION, ENABLE_ACTION
from capabilities.webhooks.domain.instance_upgrade import InstanceUpgrade, plan_instance_upgrade
from contracts.operations.codes import ErrorCode
from contracts.records import IncrementAttribute, SetAttribute
from contracts.security import slack_actor_reference

_INSTANCE_TARGET = "webhook_instance"
UNREFERENCED = "unreferenced"
_INSTANCE_REF = "instance_ref"


@dataclass(frozen=True)
class NewLegacyWebhook:
    """A legacy record to write: its id (the URL token), its reference and every attribute as a plain value.

    The id and the attributes hold the URL token, so they are kept out of ``repr``.
    """

    id: str
    instance_ref: str
    attributes: Mapping[str, Any]

    def __repr__(self) -> str:
        return f"NewLegacyWebhook(instance_ref={self.instance_ref!r})"


@dataclass(frozen=True)
class WebhookCreation:
    """A legacy create: the record's reference, and its id (the URL token) when the write succeeded."""

    instance_ref: str
    id: str | None

    def __repr__(self) -> str:
        return f"WebhookCreation(instance_ref={self.instance_ref!r}, created={self.id is not None})"


@dataclass(frozen=True)
class WebhookToggle:
    """A toggle that wrote: whether the webhook is now enabled, its reference and the revision written."""

    enabled: bool
    instance_ref: str | None
    revision: int


def new_legacy_webhook(
    channel: str, user_id: str, name: str, hook_type: str, *, tenant: str, created_at: datetime
) -> NewLegacyWebhook:
    """The record the legacy create writes: the legacy attributes and the instance shape on the Slack ``tenant``.

    The shape is the upgrade job's own plan for the record (the reference, the legacy tier, the
    destination, revision 1 and the version marker), so the job leaves the record alone.
    """
    id = str(uuid.uuid4())
    legacy: dict[str, Any] = {
        "id": id,
        "channel": channel,
        "name": name,
        "created_at": str(created_at),
        "active": True,
        "user_id": user_id,
        "invocation_count": 0,
        "acknowledged_count": 0,
        "hook_type": hook_type,
    }
    plan = plan_instance_upgrade(legacy, tenant, new_ref=lambda: str(uuid.uuid4()))
    if not isinstance(plan, InstanceUpgrade):
        raise ValueError("a new legacy webhook record must map to the instance shape")
    shape: dict[str, Any] = {}
    for change in plan.changes:
        if isinstance(change, SetAttribute):
            shape[change.attribute] = change.value
        elif isinstance(change, IncrementAttribute):
            shape[change.attribute] = shape.get(change.attribute, 0) + change.delta
    return NewLegacyWebhook(id=id, instance_ref=shape[_INSTANCE_REF], attributes=legacy | shape)


def slack_audit_caller(body: Mapping[str, Any]) -> AuditCaller:
    """The audit caller of a Slack interaction: the user, issued by their own workspace, on the chat surface."""
    user = body["user"]
    team_id = user.get("team_id") or body["team"]["id"]
    return AuditCaller(actor=slack_actor_reference(team_id=team_id, user_id=user["id"]), surface=AuditSurface.CHAT)


def toggle_action(enabled: bool) -> str:
    """The audit action of a toggle that left the webhook ``enabled`` or not."""
    return ENABLE_ACTION if enabled else DISABLE_ACTION


def legacy_admin_event(
    caller: AuditCaller,
    action: str,
    instance_ref: str,
    revision: int | None,
    occurred_at: datetime,
    *,
    error_code: ErrorCode | None = None,
) -> AuditEvent:
    """The audit record of a legacy Slack admin write: applied at ``revision``, or failed with ``error_code``."""
    return AuditEvent(
        actor=caller.actor,
        action=action,
        target=AuditTarget(kind=_INSTANCE_TARGET, id=instance_ref, revision=revision),
        outcome=AuditOutcome.APPLIED if error_code is None else AuditOutcome.FAILED,
        surface=caller.surface,
        occurred_at=occurred_at,
        error_code=error_code,
    )
