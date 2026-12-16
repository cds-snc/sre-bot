"""Builds a kind's ManagedWriter on the resolved records contract, audit trail and authorizer."""

from pydantic import BaseModel

from capabilities.audit.api import build_audit_trail
from capabilities.managed_content.domain import ManagedKind
from capabilities.managed_content.service import ManagedWriter
from capabilities.managed_content.settings import ManagedContentSettings, get_managed_content_settings
from capabilities.managed_content.store import VersionStore, managed_content_table
from contracts.records import RecordStore
from contracts.security import Authorizer
from contracts.services import ServiceResolver


def table_name_for[T: BaseModel](kind: ManagedKind[T], settings: ManagedContentSettings) -> str:
    """The table a kind's retention picks: the expiring table for a time-based expiry, else the versioned one."""
    return settings.expiring_table_name if kind.expiring else settings.versioned_table_name


def build_managed_writer[T: BaseModel](kind: ManagedKind[T], services: ServiceResolver) -> ManagedWriter[T]:
    """The kind's writer over the registry's records contract, in the table its retention picks."""
    settings = get_managed_content_settings()
    table = managed_content_table(table_name_for(kind, settings))
    return ManagedWriter(
        kind,
        versions=VersionStore(services.get(RecordStore), table),
        audit=build_audit_trail(services),
        authorizer=services.get(Authorizer),
        settings=settings,
    )
