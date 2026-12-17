"""Builds the people store on the resolved records contract, the audit trail and the [people] settings, and its imports."""

from capabilities.audit.api import build_audit_trail
from capabilities.directory.api import DirectoryProvider, get_directory_provider
from capabilities.people.domain import IdentityProvider
from capabilities.people.service import IdentityImport, ImportPolicy
from capabilities.people.settings import get_people_settings
from capabilities.people.store import RecordPeople, people_table
from contracts.records import RecordStore
from contracts.services import ServiceResolver
from contracts.workplace import ConfiguredSystems, WorkplaceSystem


def build_record_people(services: ServiceResolver) -> RecordPeople:
    """People over the registry's records contract, in the configured table."""
    settings = get_people_settings()
    return RecordPeople(
        services.get(RecordStore),
        people_table(settings.table_name),
        build_audit_trail(services),
        max_merge_hops=settings.max_merge_hops,
    )


def build_google_import(services: ServiceResolver, *, directory: DirectoryProvider | None = None) -> IdentityImport:
    """The Google Directory import of the configured Google tenant, on the configured directory unless one is given."""
    settings = get_people_settings()
    policy = ImportPolicy(
        idp=IdentityProvider.GOOGLE,
        tenant=services.get(ConfiguredSystems).tenants()[WorkplaceSystem.GOOGLE],
        non_human_org_units=settings.google_non_human_org_units,
        max_deactivations=settings.google_import_max_deactivations,
        max_identities=settings.google_import_max_identities,
    )
    return IdentityImport(build_record_people(services), directory or get_directory_provider(), policy)
