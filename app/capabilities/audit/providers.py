"""Builds the audit trail on the resolved records contract and the [audit] settings."""

from capabilities.audit.settings import get_audit_settings
from capabilities.audit.store import RecordAuditTrail, audit_table
from contracts.records import RecordStore
from contracts.services import ServiceResolver


def build_record_audit_trail(services: ServiceResolver) -> RecordAuditTrail:
    """A trail over the registry's records contract, writing to the configured table."""
    settings = get_audit_settings()
    return RecordAuditTrail(services.get(RecordStore), audit_table(settings.table_name), settings)
