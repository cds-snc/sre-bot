"""Behavior tests for how the people store reads items it cannot map.

Items are written straight into the in-memory records store in the stored layout. A person item
with a value outside its enum reads as unreadable rather than a guessed person, and a link to a
provider or platform this build does not know is skipped and logged, while the person's other
links still read (decisions/cloud-portability.md, persisted enum values).
"""

import pytest
from structlog.testing import capture_logs

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.people.api import Identity, IdentityProvider, Profile
from capabilities.people.domain import EmailKeyer
from capabilities.people.store.items import people_table
from capabilities.people.store.people import RecordPeople
from contracts.operations.codes import ErrorCode
from contracts.records import SetAttribute
from contracts.security import ActorKind, ActorReference
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

KEYER = EmailKeyer.from_secret("a-test-email-key-secret-of-32-chars!")

TABLE = people_table("sre_bot_people")
CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="urn:sre-bot:test", subject="people-import"),
    surface=AuditSurface.JOB,
)
ALICE = Identity(IdentityProvider.GOOGLE, "C0123abc", "1048576")


async def test_a_person_with_an_unknown_status_is_unreadable() -> None:
    records = InMemoryRecordStore()
    people = RecordPeople(records, TABLE, InMemoryAuditTrail(), max_merge_hops=5, keyer=KEYER)
    alice = (await people.create_person(CALLER, ALICE, Profile())).data
    assert alice is not None
    records.update(TABLE, {"pk": f"person#{alice.id}", "sk": "person"}, [SetAttribute("status", "suspended")])

    with capture_logs() as logs:
        result = await people.get_person(alice.id)

    assert result.error_code == ErrorCode.PERSON_RECORD_UNREADABLE
    assert [log["event"] for log in logs] == ["people_person_record_unreadable"]


async def test_a_link_to_an_unknown_provider_is_skipped_and_logged() -> None:
    records = InMemoryRecordStore()
    people = RecordPeople(records, TABLE, InMemoryAuditTrail(), max_merge_hops=5, keyer=KEYER)
    alice = (await people.create_person(CALLER, ALICE, Profile())).data
    assert alice is not None
    records.put(
        TABLE,
        {
            "pk": f"person#{alice.id}",
            "sk": "identity#okta#tenant#subject",
            "provenance": "admin",
            "linked_at": "2026-12-17T00:00:00+00:00",
        },
    )

    with capture_logs() as logs:
        result = await people.links(alice.id)

    assert [link.target for link in result.data or ()] == [ALICE]
    assert [log["event"] for log in logs] == ["people_link_record_unreadable"]
