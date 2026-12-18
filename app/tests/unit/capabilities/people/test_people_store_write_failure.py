"""Behavior tests for how the people store's writes fail.

The store runs over the in-memory records store. A records store whose atomic write reports a
transient error stands in for throttling or a concurrent write: the error passes through, nothing
is written and the audit event records the failure. An audit trail that cannot record leaves a
committed write committed. Inputs the store can never key, an account without a tenant or on an
unknown platform, raise before any write.
"""

from collections.abc import Sequence

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, AuditOutcome, AuditSurface
from capabilities.people.api import Account, Identity, IdentityProvider, Profile, Provenance
from capabilities.people.domain import EmailKeyer
from capabilities.people.store.items import people_table
from capabilities.people.store.people import RecordPeople
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.records import AtomicWriteResult, RecordWrite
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


class ThrottledRecordStore(InMemoryRecordStore):
    """Reports every atomic write as stopped by throttling, writing nothing."""

    def write_atomically(self, writes: Sequence[RecordWrite]) -> OperationResult[AtomicWriteResult]:
        return OperationResult.transient_error(message="throttled", error_code=ErrorCode.WRITE_CONFLICT)


async def test_a_transient_write_failure_passes_through_writes_nothing_and_is_audited() -> None:
    records = ThrottledRecordStore()
    audit = InMemoryAuditTrail()
    people = RecordPeople(records, TABLE, audit, max_merge_hops=5, keyer=KEYER)

    result = await people.create_person(CALLER, ALICE, Profile())

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert records.read_all(TABLE, max_items=10).data == []
    assert [(event.action, event.outcome) for event in audit.events] == [("people.person.create", AuditOutcome.FAILED)]


async def test_an_audit_trail_that_cannot_record_leaves_the_write_committed() -> None:
    records = InMemoryRecordStore()
    people = RecordPeople(records, TABLE, InMemoryAuditTrail(fail=True), max_merge_hops=5, keyer=KEYER)

    created = await people.create_person(CALLER, ALICE, Profile())

    assert created.is_success and created.data is not None
    assert (await people.person_for(ALICE)).data == created.data


@pytest.mark.parametrize("account", [Account("slack", None, "U0001"), Account("irc", "net", "nick")])
async def test_an_account_the_store_cannot_key_raises_before_any_write(account: Account) -> None:
    records = InMemoryRecordStore()
    people = RecordPeople(records, TABLE, InMemoryAuditTrail(), max_merge_hops=5, keyer=KEYER)
    alice = (await people.create_person(CALLER, ALICE, Profile())).data
    assert alice is not None
    before = records.read_all(TABLE, max_items=10).data

    with pytest.raises(ValueError):
        await people.link(CALLER, alice.id, account, Provenance.ADMIN)
    assert records.read_all(TABLE, max_items=10).data == before


async def test_a_link_without_a_known_provenance_raises() -> None:
    people = RecordPeople(InMemoryRecordStore(), TABLE, InMemoryAuditTrail(), max_merge_hops=5, keyer=KEYER)
    alice = (await people.create_person(CALLER, ALICE, Profile())).data
    assert alice is not None

    with pytest.raises(ValueError):
        await people.link(CALLER, alice.id, Account("slack", "T1", "U1"), "email_match")  # type: ignore[arg-type]
