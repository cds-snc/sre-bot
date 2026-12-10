"""Unit tests for the audit records an SNS subscription change leaves on the legacy webhook route.

The event builder is pure; the recorder runs over the in-memory RecordStore behind a minimal
service resolver, and the stored audit item is read back, since that is what an auditor reads.
The actor is the topic, a machine vouched for by SNS's signature; no URL token is recorded.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from capabilities.audit.api import AuditOutcome, AuditSurface
from capabilities.audit.settings import get_audit_settings
from capabilities.audit.store import audit_table
from capabilities.webhooks.service import SnsSubscriptionChange, record_sns_subscription, sns_subscription_event
from contracts.records import RecordQuery, RecordStore
from contracts.security import ActorKind
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.unit.capabilities.webhooks.conftest import install_webhooks_files

pytestmark = pytest.mark.unit

TOPIC = f"arn:aws:sns:ca-central-1:{'4' * 12}:alerts"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _audit_table(tmp_path: Path) -> Iterator[None]:
    """Add an empty [audit] table, so the trail writes to the default table name."""
    install_webhooks_files(tmp_path, base="[webhooks]\n[audit]\n")
    get_audit_settings.cache_clear()
    yield
    get_audit_settings.cache_clear()


class _Services:
    def __init__(self, records: InMemoryRecordStore) -> None:
        self._records = records

    def get(self, service_type: type[Any]) -> Any:
        assert service_type is RecordStore
        return self._records


def test_a_confirmation_is_an_applied_subscription_confirm_by_the_topic() -> None:
    event = sns_subscription_event(SnsSubscriptionChange.CONFIRMED, TOPIC, "ref-1", NOW)

    assert event.action == "webhooks.subscription.confirm"
    assert event.actor.identity == (ActorKind.MACHINE, "aws-sns", TOPIC)
    assert (event.target.kind, event.target.id) == ("webhook_instance", "ref-1")
    assert event.outcome is AuditOutcome.APPLIED
    assert event.surface is AuditSurface.WEBHOOK
    assert event.occurred_at == NOW
    assert event.source_address is None


def test_an_unsubscribe_is_an_applied_subscription_delete() -> None:
    event = sns_subscription_event(SnsSubscriptionChange.UNSUBSCRIBED, TOPIC, "ref-1", NOW)

    assert event.action == "webhooks.subscription.delete"
    assert event.outcome is AuditOutcome.APPLIED


def test_an_instance_without_a_reference_is_named_unreferenced_never_by_its_url() -> None:
    event = sns_subscription_event(SnsSubscriptionChange.CONFIRMED, TOPIC, None, NOW)

    assert event.target.id == "unreferenced"


async def test_the_recorder_stores_one_audit_item_under_the_instance() -> None:
    records = InMemoryRecordStore()

    await record_sns_subscription(_Services(records), SnsSubscriptionChange.CONFIRMED, TOPIC, "ref-1")

    stored = records.query(audit_table("sre_bot_audit_trail"), RecordQuery(partition="webhook_instance#ref-1"))
    assert stored.is_success
    [item] = list(stored.data or [])
    assert item["action"] == "webhooks.subscription.confirm"
    assert item["surface"] == "webhook"


async def test_a_recorder_failure_never_raises() -> None:
    class _Broken:
        def get(self, service_type: type[Any]) -> Any:
            raise LookupError("no records contract")

    await record_sns_subscription(_Broken(), SnsSubscriptionChange.UNSUBSCRIBED, TOPIC, "ref-1")
