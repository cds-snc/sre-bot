"""Builders for the WebhookAdmin unit tests.

Instances and inbox items are seeded into ``InMemoryRecordStore`` in their stored shapes, audit
events land in ``InMemoryAuditTrail``, and the clock and per-call write ids are fixed, so a test
asserts on the stored items, the returned results and the recorded events.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.webhooks.domain.admin import RevisionMatch
from capabilities.webhooks.domain.inbox import InboxItem, ItemKind, ItemState, item_key
from capabilities.webhooks.domain.kinds import Owner, TeamConversation
from capabilities.webhooks.schemas import sender_kinds_content_kind
from capabilities.webhooks.service import WebhookAdminService
from capabilities.webhooks.settings import get_webhooks_settings
from capabilities.webhooks.store import RecordInboxStore, RecordWebhookStore, inbox_record, inbox_table, instances_table
from contracts.operations import OperationResult
from contracts.records import ExpectedValue, RecordChange, RecordTable
from contracts.security import ActorKind, ActorReference
from contracts.workplace import WorkplaceSystem
from infrastructure.content.in_memory import InMemoryContentCatalogue
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.unit.capabilities.webhooks.conftest import build_kind, kind_document

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
INSTANCES = instances_table("webhooks")
INBOX = inbox_table("inbox")
TENANT = "T1"
CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.USER, issuer="https://idp.test.invalid", subject="subject-1"),
    surface=AuditSurface.API,
    source_address="192.0.2.10",
)
TEAM_CONVERSATION = TeamConversation(system=WorkplaceSystem.SLACK, tenant=TENANT, conversation_id="C-TEAM")
OWNER = Owner(team="sre", contact=TEAM_CONVERSATION)
STORED_OWNER = {"team": "sre", "contact": {"system": "slack", "tenant": TENANT, "conversation_id": "C-TEAM"}}


def stored_instance(ref: str = "ref-1", url_id: str | None = None, **overrides: Any) -> dict[str, Any]:
    """A provisioned instance at revision 3; an override of None removes the attribute."""
    item: dict[str, Any] = {
        "id": url_id or f"url-{ref}",
        "name": "budgets",
        "channel": "C-LEGACY",
        "active": True,
        "instance_ref": ref,
        "protocol": "aws_sns",
        "sender_kinds": ["budget-alert"],
        "destinations": [{"system": "slack", "tenant": TENANT, "conversation_id": "C1", "triage": True}],
        "owner": STORED_OWNER,
        "auth_tier": "legacy",
        "revision": 3,
    }
    item.update(overrides)
    return {name: value for name, value in item.items() if value is not None}


def stored_item(
    delivery_id: str,
    ref: str = "ref-1",
    *,
    minutes_ago: int = 10,
    state: ItemState = ItemState.DEAD,
    last_error: str | None = "attempts",
    **changes: Any,
) -> dict[str, Any]:
    """An inbox item in its stored shape, received ``minutes_ago`` before NOW and finished in ``state``."""
    received = NOW - timedelta(minutes=minutes_ago)
    values: dict[str, Any] = {
        "key": item_key(ref, delivery_id),
        "instance_ref": ref,
        "delivery_id": delivery_id,
        "protocol": "aws_sns",
        "kind": ItemKind.EVENT,
        "envelope": {"secret": "payload text"},
        "received_at": received,
        "expires_at": int(received.timestamp()) + 3600,
        "state": state,
        "owner": None,
        "due_at": None,
        "attempts": 8,
        "done_targets": frozenset({"post:slack:T1:C1"}),
        "fingerprint": ("x_custom",),
    }
    values.update(changes)
    record = inbox_record(InboxItem(**values))
    if last_error is not None:
        record["last_error"] = last_error
    return record


def named(*revisions: int) -> RevisionMatch:
    """The match of an If-Match naming ``revisions``."""
    return RevisionMatch(revisions=frozenset(revisions))


ANY_REVISION = RevisionMatch(any_revision=True)


class Interleaved(InMemoryRecordStore):
    """Runs ``before`` ahead of each of the first ``times`` guarded updates; a callable gets the attempt's index.

    With ``answer_lost`` it reports those updates' guards unmet even when they were written, as an SDK
    retry that found its own write does.
    """

    def __init__(
        self,
        before: Sequence[RecordChange] | Callable[[int], Sequence[RecordChange]] = (),
        *,
        answer_lost: bool = False,
        times: int = 1,
    ) -> None:
        super().__init__()
        self._before = before
        self._answer_lost = answer_lost
        self._left = times
        self.guarded_updates = 0

    def update(
        self,
        table: RecordTable,
        key: dict[str, Any],
        changes: Sequence[RecordChange],
        *,
        expected: Mapping[str, ExpectedValue] | None = None,
    ) -> OperationResult:
        if expected is None:
            return super().update(table, key, changes, expected=expected)
        self.guarded_updates += 1
        if self._left == 0:
            return super().update(table, key, changes, expected=expected)
        self._left -= 1
        before = self._before(self.guarded_updates - 1) if callable(self._before) else self._before
        if before:
            super().update(table, key, before)
        written = super().update(table, key, changes, expected=expected)
        return OperationResult.success(data=None, message="Guard not satisfied") if self._answer_lost else written


class Systems:
    """One configured Slack workspace."""

    def tenants(self) -> Mapping[WorkplaceSystem, str]:
        return {WorkplaceSystem.SLACK: TENANT}


@dataclass
class Admin:
    service: WebhookAdminService
    records: InMemoryRecordStore
    audit: InMemoryAuditTrail

    def stored(self, ref: str = "ref-1") -> dict[str, Any]:
        result = self.records.get(INSTANCES, {"id": f"url-{ref}"})
        assert isinstance(result.data, dict)
        return result.data


def admin(
    *items: dict[str, Any],
    inbox: Iterable[dict[str, Any]] = (),
    kinds: Sequence[dict[str, Any]] = (),
    write_ids: Iterable[str] | None = None,
    records: InMemoryRecordStore | None = None,
    audit_fails: bool = False,
) -> Admin:
    """A service over seeded tables; ``kinds`` are sender-kind documents added to budget-alert."""
    store = records or InMemoryRecordStore()
    for item in items:
        store.put(INSTANCES, item)
    for record in inbox:
        store.put(INBOX, record)
    catalogue = InMemoryContentCatalogue()
    for document in (kind_document(), *kinds):
        catalogue.add(sender_kinds_content_kind(), document["id"], build_kind(document))
    audit = InMemoryAuditTrail(fail=audit_fails)
    ids = iter(write_ids or (f"write-{n}" for n in range(1000)))
    service = WebhookAdminService(
        instances=RecordWebhookStore(store, INSTANCES),
        inbox=RecordInboxStore(store, INBOX),
        audit=audit,
        catalogue=catalogue,
        systems=Systems(),
        settings=get_webhooks_settings(),
        clock=lambda: NOW,
        new_write_id=lambda: next(ids),
    )
    return Admin(service, store, audit)
