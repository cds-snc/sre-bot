"""Public surface of the audit capability: the record shape, the ``AuditTrail`` Protocol and its provider.

Features and capabilities import this module only (decisions/plugin-architecture.md). An emitter
takes the ``AuditCaller`` its binding built and records one ``AuditEvent`` per audited action
after its change commits, or when it refuses one for a reason other than a missing permission
(the authorizer's ``authorization_decision`` is that record), awaiting ``record``. A failed record never undoes the change: the trail logs the
whole event at ERROR and the emitter carries on (decisions/observability.md, Audit records).
"""

from typing import Protocol, runtime_checkable

from capabilities.audit.domain import (
    AuditCaller,
    AuditEvent,
    AuditOutcome,
    AuditSurface,
    AuditTarget,
    entrypoint_caller,
    job_caller,
    neutralise_reason,
)
from contracts.operations.result import OperationResult
from contracts.services import ServiceResolver

__all__ = [
    "AuditCaller",
    "AuditEvent",
    "AuditOutcome",
    "AuditSurface",
    "AuditTarget",
    "AuditTrail",
    "build_audit_trail",
    "entrypoint_caller",
    "job_caller",
    "neutralise_reason",
]


@runtime_checkable
class AuditTrail(Protocol):
    """Records audit events; never raises."""

    async def record(self, event: AuditEvent) -> OperationResult[None]:
        """Log the event on the security audit logger, then store it.

        Returns success once stored; a transient or permanent error when the store refused or
        failed, after logging the whole event at ERROR.
        """
        ...


def build_audit_trail(services: ServiceResolver) -> AuditTrail:
    """The audit trail on the resolved records contract and the [audit] table."""
    from capabilities.audit.providers import build_record_audit_trail  # noqa: PLC0415 - providers import the store, which imports this module

    return build_record_audit_trail(services)
