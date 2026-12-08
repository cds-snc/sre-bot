"""The audit trail on the records contract: one log line on the security audit logger, then one stored item.

An async port over the sync ``RecordStore``: the put runs in one ``asyncio.to_thread`` inside the
adapter, never in its callers (decisions/outbound-clients.md async ports). The record follows the
emitter's commit, so a failed or raising put is logged with the whole event at ERROR, which is the
record of last resort (NIST SP 800-53 AU-5), and reported, never raised
(decisions/observability.md, Audit records).

The table is the existing ``sre_bot_audit_trail``: partition ``resource_id`` holds
``<target kind>#<target id>`` and sort ``timestamp_correlation_id`` holds
``<occurred_at>#<event id>``, so a target's records read in time order. Its two indexes stay
undeclared and unused until the table's next task.
"""

import asyncio
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog

from capabilities.audit.api import AuditEvent, AuditTrail, neutralise_reason
from capabilities.audit.settings import AuditSettings
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.records import KeySchema, RecordStore, RecordTable

SECURITY_AUDIT_LOGGER = "security_audit"
AUDIT_EVENT = "audit_event"
AUDIT_STORE_FAILED = "audit_store_failed"
EXPIRY_ATTRIBUTE = "ttl_timestamp"

_PARTITION = "resource_id"
_SORT = "timestamp_correlation_id"

logger = structlog.get_logger(SECURITY_AUDIT_LOGGER)


def audit_table(name: str) -> RecordTable:
    """The audit table: keyed by target, then by time and event id."""
    return RecordTable(name=name, key=KeySchema(partition=_PARTITION, sort=_SORT))


def _new_event_id() -> str:
    return str(uuid.uuid7())


class RecordAuditTrail(AuditTrail):
    """Logs each event on ``security_audit`` and stores it in the audit table."""

    def __init__(
        self,
        records: RecordStore,
        table: RecordTable,
        settings: AuditSettings,
        *,
        new_id: Callable[[], str] = _new_event_id,
    ) -> None:
        self._records = records
        self._table = table
        self._settings = settings
        self._new_id = new_id

    async def record(self, event: AuditEvent) -> OperationResult[None]:
        """Log the event, then store it; a failed store write is logged at ERROR and returned."""
        fields = self._fields(event)
        logger.info(AUDIT_EVENT, **fields)
        item = {
            _PARTITION: f"{event.target.kind}#{event.target.id}",
            _SORT: f"{fields['occurred_at']}#{fields['event_id']}",
            EXPIRY_ATTRIBUTE: int((datetime.now(UTC) + timedelta(days=self._settings.retention_days)).timestamp()),
            **fields,
        }
        try:
            result: OperationResult[None] = await asyncio.to_thread(self._records.put, self._table, item)
        except Exception as error:  # noqa: BLE001 - an audit write never raises into the emitter
            logger.error(AUDIT_STORE_FAILED, **fields, store_error_code=ErrorCode.AUDIT_STORE_FAILED, exc_info=error)
            return OperationResult.transient_error(message="the audit store raised", error_code=ErrorCode.AUDIT_STORE_FAILED)
        if not result.is_success:
            logger.error(AUDIT_STORE_FAILED, **fields, store_error_code=result.error_code, store_status=result.status.value)
        return result

    def _fields(self, event: AuditEvent) -> dict[str, Any]:
        reason = neutralise_reason(event.reason, max_chars=self._settings.reason_max_chars) if event.reason else None
        request_id = event.request_id or structlog.contextvars.get_contextvars().get("request_id")
        fields: dict[str, Any] = {
            "event_id": self._new_id(),
            "occurred_at": event.occurred_at.isoformat(),
            "action": event.action,
            "outcome": event.outcome.value,
            "surface": event.surface.value,
            "actor_kind": event.actor.kind.value,
            "actor_issuer": event.actor.issuer,
            "actor_subject": event.actor.subject,
            "target_kind": event.target.kind,
            "target_id": event.target.id,
        }
        optional = {
            "target_revision": event.target.revision,
            "error_code": event.error_code.value if event.error_code else None,
            "source_address": event.source_address,
            "request_id": request_id,
            "reason": reason,
        }
        return fields | {key: value for key, value in optional.items() if value is not None}
