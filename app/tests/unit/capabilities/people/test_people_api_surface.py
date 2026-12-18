"""Behavior tests for the people capability's public surface.

The provider is resolved over the fake service registry, whose records contract is the in-memory
store, so a caller holding only a service resolver can create a person and find it in the
configured table. The exported types are inspected for the fields the people decision forbids:
no kind, role or permission on anything api.py exports, and no email or name in any key.
"""

import dataclasses
from datetime import UTC, datetime

import pytest
import svcs

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.people import api
from capabilities.people.api import Identity, IdentityProvider, People, Profile, build_people
from capabilities.people.settings import PeopleSettings
from capabilities.people.store.items import people_table
from contracts.records import RecordStore
from contracts.security import ActorKind, ActorReference
from tests.fixtures.service_registry import build_fake_service_registry

pytestmark = pytest.mark.unit

CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="urn:sre-bot:test", subject="people-import"),
    surface=AuditSurface.JOB,
)
FORBIDDEN = ("kind", "role", "permission")


def test_api_exports_no_kind_role_or_permission_field() -> None:
    exported = [getattr(api, name) for name in api.__all__]
    fields = {field.name for item in exported if dataclasses.is_dataclass(item) for field in dataclasses.fields(item)}

    assert fields
    assert not [name for name in fields if any(word in name for word in FORBIDDEN)]


async def test_the_provider_writes_people_keyed_by_ids_only_in_the_configured_table() -> None:
    email = "someone@example.test"
    with svcs.Container(build_fake_service_registry()) as services:
        people = build_people(services)
        created = await people.create_person(
            CALLER, Identity(IdentityProvider.GOOGLE, "C0123abc", "1048576"), Profile(display_name="Some One", email=email)
        )
        records = services.get(RecordStore)

    assert isinstance(people, People)
    assert created.is_success and created.data is not None
    items = records.read_all(people_table(PeopleSettings.model_fields["table_name"].default), max_items=10).data or []
    keys = [str(item[key]) for item in items for key in ("pk", "sk")]
    assert len(items) == 3
    assert not [key for key in keys if email in key or "Some One" in key]
    assert created.data.created_at <= datetime.now(UTC)
