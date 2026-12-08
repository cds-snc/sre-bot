"""Behavior tests for the audit trail on the records contract: one log line, then one stored item.

The trail runs over the in-memory RecordStore, or a stub whose put fails or raises, and log
lines are captured with structlog's capture_logs. Assertions read the stored item and the
captured events, since those are what an auditor reads; no attribute outside the record shape
(an email, a payload) may appear in either.
"""

from datetime import UTC, datetime
from typing import Any

import pytest
import structlog
from structlog.testing import capture_logs

from capabilities.audit.api import AuditEvent, AuditOutcome, AuditSurface, AuditTarget
from capabilities.audit.settings import AuditSettings
from capabilities.audit.store import AUDIT_EVENT, AUDIT_STORE_FAILED, RecordAuditTrail, audit_table
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.records import RecordQuery, RecordTable
from contracts.security import ActorKind, ActorReference
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

ACTOR = ActorReference(
    kind=ActorKind.USER,
    issuer="https://idp.test.invalid",
    subject="user:default/someone",
    display_email="someone@example.invalid",
)
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
EVENT_ID = "0193a1b2-0000-7000-8000-000000000001"


def _event(**changes: Any) -> AuditEvent:
    values: dict[str, Any] = {
        "actor": ACTOR,
        "action": "webhooks.instance.update",
        "target": AuditTarget(kind="webhook_instance", id="instance-1", revision=3),
        "outcome": AuditOutcome.APPLIED,
        "surface": AuditSurface.API,
        "occurred_at": NOW,
        "source_address": "192.0.2.10",
        "reason": "rotate\nafter a leak",
    }
    values.update(changes)
    return AuditEvent(**values)


def _settings(**values: Any) -> AuditSettings:
    return AuditSettings.model_validate({"table_name": "audit", "retention_days": 90, "reason_max_chars": 500} | values)


def _trail(records: Any, **settings: Any) -> RecordAuditTrail:
    resolved = _settings(**settings)
    return RecordAuditTrail(records, audit_table(resolved.table_name), resolved, new_id=lambda: EVENT_ID)


def _stored(records: InMemoryRecordStore) -> list[dict[str, Any]]:
    result = records.query(audit_table("audit"), RecordQuery(partition="webhook_instance#instance-1"))
    assert result.is_success
    return list(result.data or [])


async def test_a_recorded_event_is_stored_under_its_target_in_time_order() -> None:
    records = InMemoryRecordStore()

    result = await _trail(records).record(_event())

    assert result.is_success
    [item] = _stored(records)
    assert item["resource_id"] == "webhook_instance#instance-1"
    assert item["timestamp_correlation_id"] == f"{NOW.isoformat()}#{EVENT_ID}"
    assert {key: item[key] for key in item if key not in {"resource_id", "timestamp_correlation_id", "ttl_timestamp"}} == {
        "event_id": EVENT_ID,
        "occurred_at": NOW.isoformat(),
        "action": "webhooks.instance.update",
        "outcome": "applied",
        "surface": "api",
        "actor_kind": "user",
        "actor_issuer": "https://idp.test.invalid",
        "actor_subject": "user:default/someone",
        "target_kind": "webhook_instance",
        "target_id": "instance-1",
        "target_revision": 3,
        "source_address": "192.0.2.10",
        "reason": "rotate after a leak",
    }


async def test_the_item_expires_after_the_retention_setting() -> None:
    records = InMemoryRecordStore()

    await _trail(records, retention_days=30).record(_event())

    [item] = _stored(records)
    expected = int(datetime.now(UTC).timestamp()) + 30 * 86400
    assert abs(item["ttl_timestamp"] - expected) < 60


async def test_the_email_never_enters_the_record_or_the_log() -> None:
    """The actor's display email is display only (people-and-accounts.md); the identity is kind, issuer, subject."""
    records = InMemoryRecordStore()

    with capture_logs() as events:
        await _trail(records).record(_event())

    assert "someone@example.invalid" not in repr(_stored(records))
    assert "someone@example.invalid" not in repr(events)


async def test_one_info_line_is_logged_before_the_store_write() -> None:
    order: list[str] = []

    class _OrderedStore(InMemoryRecordStore):
        def put(self, table: RecordTable, item: dict[str, Any]) -> OperationResult:
            order.append("put")
            return super().put(table, item)

    with capture_logs(processors=[lambda _logger, _name, event: order.append(event["event"]) or event]) as events:
        await _trail(_OrderedStore()).record(_event())

    assert order == [AUDIT_EVENT, "put"]
    [line] = events
    assert line["log_level"] == "info"
    assert line["action"] == "webhooks.instance.update"
    assert line["outcome"] == "applied"
    assert line["actor_subject"] == "user:default/someone"
    assert line["event_id"] == EVENT_ID


async def test_the_reason_is_neutralised_and_capped_by_the_setting() -> None:
    records = InMemoryRecordStore()

    await _trail(records, reason_max_chars=8).record(_event(reason="rotate\r\nafter a leak"))

    [item] = _stored(records)
    assert item["reason"] == "rotate …"


async def test_the_request_id_comes_from_the_bound_log_context_when_the_event_has_none() -> None:
    records = InMemoryRecordStore()

    with structlog.contextvars.bound_contextvars(request_id="req-from-context"):
        await _trail(records).record(_event())
        await _trail(records).record(_event(occurred_at=NOW.replace(minute=1), request_id="req-explicit"))

    first, second = _stored(records)
    assert first["request_id"] == "req-from-context"
    assert second["request_id"] == "req-explicit"


async def test_a_refused_event_stores_its_error_code() -> None:
    records = InMemoryRecordStore()

    await _trail(records).record(_event(outcome=AuditOutcome.REFUSED, error_code=ErrorCode.INVALID_STATE_TRANSITION))

    [item] = _stored(records)
    assert (item["outcome"], item["error_code"]) == ("refused", "INVALID_STATE_TRANSITION")


async def test_a_failed_store_write_logs_the_whole_event_at_error_and_does_not_raise() -> None:
    """The log line is the record of last resort (NIST AU-5(5)); the caller's change stands."""

    class _FailingStore(InMemoryRecordStore):
        def put(self, table: RecordTable, item: dict[str, Any]) -> OperationResult:
            return OperationResult.transient_error(message="throttled", error_code=ErrorCode.RATE_LIMITED)

    with capture_logs() as events:
        result = await _trail(_FailingStore()).record(_event())

    assert result.status is OperationStatus.TRANSIENT_ERROR
    failed = [event for event in events if event["event"] == AUDIT_STORE_FAILED]
    assert len(failed) == 1
    assert failed[0]["log_level"] == "error"
    assert failed[0]["store_error_code"] == "RATE_LIMITED"
    assert failed[0]["action"] == "webhooks.instance.update"
    assert failed[0]["target_id"] == "instance-1"


async def test_a_store_that_raises_is_reported_as_a_transient_failure() -> None:
    class _RaisingStore(InMemoryRecordStore):
        def put(self, table: RecordTable, item: dict[str, Any]) -> OperationResult:
            raise RuntimeError("connection reset")

    with capture_logs() as events:
        result = await _trail(_RaisingStore()).record(_event())

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert [event["event"] for event in events] == [AUDIT_EVENT, AUDIT_STORE_FAILED]
