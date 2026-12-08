"""Behavior tests for the audit capability's public surface.

The provider is resolved over the fake service registry, whose records contract is the in-memory
store, so the test proves a caller holding only a service resolver can record an event and find
it in the configured table.
"""

from datetime import UTC, datetime

import pytest
import svcs

from capabilities.audit.api import AuditEvent, AuditOutcome, AuditSurface, AuditTarget, AuditTrail, build_audit_trail
from capabilities.audit.settings import get_audit_settings
from capabilities.audit.store import audit_table
from contracts.records import RecordQuery, RecordStore
from contracts.security import ActorKind, ActorReference
from tests.fixtures.service_registry import build_fake_service_registry

pytestmark = pytest.mark.unit


async def test_the_provider_records_into_the_configured_table() -> None:
    event = AuditEvent(
        actor=ActorReference(kind=ActorKind.USER, issuer="https://idp.test.invalid", subject="user:default/someone"),
        action="webhooks.instance.create",
        target=AuditTarget(kind="webhook_instance", id="instance-9", revision=1),
        outcome=AuditOutcome.APPLIED,
        surface=AuditSurface.API,
        occurred_at=datetime(2026, 12, 8, tzinfo=UTC),
    )

    with svcs.Container(build_fake_service_registry()) as services:
        trail = build_audit_trail(services)
        result = await trail.record(event)
        records = services.get(RecordStore)

    assert isinstance(trail, AuditTrail)
    assert result.is_success
    stored = records.query(audit_table(get_audit_settings().table_name), RecordQuery(partition="webhook_instance#instance-9"))
    assert [item["action"] for item in stored.data or []] == ["webhooks.instance.create"]
