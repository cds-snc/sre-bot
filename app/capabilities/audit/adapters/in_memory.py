"""In-memory audit trail for tests of the features and capabilities that record audit events."""

from capabilities.audit.api import AuditEvent, AuditTrail
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult


class InMemoryAuditTrail(AuditTrail):
    """Keeps every recorded event in order; with ``fail`` it records nothing and reports a transient error."""

    def __init__(self, *, fail: bool = False) -> None:
        self.events: list[AuditEvent] = []
        self._fail = fail

    async def record(self, event: AuditEvent) -> OperationResult[None]:
        """Append ``event``, or report the configured failure."""
        if self._fail:
            return OperationResult.transient_error(message="audit store unavailable", error_code=ErrorCode.AUDIT_STORE_FAILED)
        self.events.append(event)
        return OperationResult.success()
