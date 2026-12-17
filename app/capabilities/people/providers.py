"""Builds the people store on the resolved records contract, the audit trail and the [people] settings."""

from capabilities.audit.api import build_audit_trail
from capabilities.people.settings import get_people_settings
from capabilities.people.store import RecordPeople, people_table
from contracts.records import RecordStore
from contracts.services import ServiceResolver


def build_record_people(services: ServiceResolver) -> RecordPeople:
    """People over the registry's records contract, in the configured table."""
    settings = get_people_settings()
    return RecordPeople(
        services.get(RecordStore),
        people_table(settings.table_name),
        build_audit_trail(services),
        max_merge_hops=settings.max_merge_hops,
    )
