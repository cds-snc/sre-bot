"""Behavior tests for the in-memory audit trail that feature and capability tests record through.

The fake keeps every event it was given in order and can be told to fail, so a caller's test can
assert both the events it emits and that a failed audit write leaves its change standing.
"""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditEvent, AuditOutcome, AuditSurface, AuditTarget, AuditTrail
from contracts.operations import ErrorCode, OperationStatus
from contracts.security import ActorKind, ActorReference

pytestmark = pytest.mark.unit

EVENT = AuditEvent(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="https://idp.test.invalid", subject="service:job"),
    action="webhooks.instance.disable",
    target=AuditTarget(kind="webhook_instance", id="instance-1"),
    outcome=AuditOutcome.APPLIED,
    surface=AuditSurface.JOB,
    occurred_at=datetime(2026, 12, 8, tzinfo=UTC),
)


def test_the_fake_implements_the_protocol() -> None:
    assert isinstance(InMemoryAuditTrail(), AuditTrail)


async def test_recorded_events_are_kept_in_order() -> None:
    trail = InMemoryAuditTrail()
    refused = replace(EVENT, outcome=AuditOutcome.REFUSED, error_code=ErrorCode.INVALID_STATE_TRANSITION)

    assert (await trail.record(EVENT)).is_success
    assert (await trail.record(refused)).is_success
    assert trail.events == [EVENT, refused]


async def test_a_failing_fake_records_nothing_and_reports_a_transient_failure() -> None:
    trail = InMemoryAuditTrail(fail=True)

    result = await trail.record(EVENT)

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert trail.events == []
