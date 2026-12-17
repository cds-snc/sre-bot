"""Contract tests for the people store, run over the in-memory and the DynamoDB records stores.

Every test drives the store through the ``People`` Protocol and reads back through it, the
records store's items or the in-memory audit trail: a claim is held by one person at a time, a
refused write changes no item, every link created or removed is audited, a removed link stays as
history and frees its claim, a person's links list in key order (accounts before identities,
whatever order they were linked in), and reads follow a merged person's tombstone to its survivor. A
merged person is written in the stored layout (``merged_into`` on the person's item), since the
join that writes it lands with a later consumer.
"""

import pytest

from capabilities.audit.api import AuditCaller, AuditOutcome, AuditSurface
from capabilities.people.api import Account, Identity, IdentityProvider, Person, Profile, Provenance
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from contracts.records import SetAttribute
from contracts.security import ActorKind, ActorReference
from tests.integration.capabilities.people.conftest import PeopleHarness

pytestmark = pytest.mark.integration

CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="urn:sre-bot:test", subject="people-import"),
    surface=AuditSurface.JOB,
)
ALICE = Identity(IdentityProvider.GOOGLE, "C0123abc", "100000000000000000001")
BOB = Identity(IdentityProvider.GOOGLE, "C0123abc", "100000000000000000002")
CAROL = Identity(IdentityProvider.GOOGLE, "C0123abc", "100000000000000000003")
SLACK = Account("slack", "T0001", "U0001")


async def _create(harness: PeopleHarness, identity: Identity) -> Person:
    result = await harness.people.create_person(CALLER, identity, Profile(display_name="Someone", email="someone@example.test"))
    assert result.is_success and result.data is not None
    return result.data


def _actions(harness: PeopleHarness) -> list[tuple[str, AuditOutcome, ErrorCode | None]]:
    return [(event.action, event.outcome, event.error_code) for event in harness.audit.events]


def _merge(harness: PeopleHarness, absorbed: Person, survivor: Person) -> None:
    result = harness.records.update(
        harness.table, {"pk": f"person#{absorbed.id}", "sk": "person"}, [SetAttribute("merged_into", survivor.id)]
    )
    assert result.is_success


async def test_a_person_created_from_an_identity_resolves_by_id_and_by_identity(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)

    assert (await harness.people.get_person(alice.id)).data == alice
    assert (await harness.people.person_for(ALICE)).data == alice
    (link,) = (await harness.people.links(alice.id)).data or ()
    assert (link.target, link.provenance) == (ALICE, Provenance.IDP)
    assert alice.primary_identity == ALICE
    assert _actions(harness) == [
        ("people.person.create", AuditOutcome.APPLIED, None),
        ("people.link.create", AuditOutcome.APPLIED, None),
    ]
    assert harness.audit.events[1].target.kind == "person_link"
    assert harness.audit.events[1].target.id.startswith(f"{alice.id}/identity#google#")


async def test_an_identity_already_claimed_creates_no_second_person(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    before = harness.items()

    result = await harness.people.create_person(CALLER, ALICE, Profile())

    assert result.error_code == ErrorCode.ALREADY_CLAIMED
    assert result.status is OperationStatus.PERMANENT_ERROR
    assert harness.items() == before
    assert (await harness.people.person_for(ALICE)).data == alice
    assert _actions(harness)[-1] == ("people.person.create", AuditOutcome.REFUSED, ErrorCode.ALREADY_CLAIMED)


async def test_an_account_linked_to_a_person_resolves_to_that_person(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)

    linked = await harness.people.link(CALLER, alice.id, SLACK, Provenance.SSO_EMAIL)

    assert linked.is_success and linked.data is not None
    assert linked.data.provenance is Provenance.SSO_EMAIL
    assert (await harness.people.person_for(SLACK)).data == alice
    assert [link.target for link in (await harness.people.links(alice.id)).data or ()] == [SLACK, ALICE]
    assert _actions(harness)[-1] == ("people.link.create", AuditOutcome.APPLIED, None)


async def test_an_account_held_by_another_person_is_refused_and_nothing_changes(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    bob = await _create(harness, BOB)
    assert (await harness.people.link(CALLER, alice.id, SLACK, Provenance.SSO_EMAIL)).is_success
    before = harness.items()

    result = await harness.people.link(CALLER, bob.id, SLACK, Provenance.ADMIN)

    assert result.error_code == ErrorCode.ALREADY_CLAIMED
    assert harness.items() == before
    assert (await harness.people.person_for(SLACK)).data == alice
    assert _actions(harness)[-1] == ("people.link.create", AuditOutcome.REFUSED, ErrorCode.ALREADY_CLAIMED)


async def test_linking_again_to_the_same_person_succeeds_and_records_nothing(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    first = await harness.people.link(CALLER, alice.id, SLACK, Provenance.SSO_EMAIL)
    events = len(harness.audit.events)

    again = await harness.people.link(CALLER, alice.id, SLACK, Provenance.SSO_EMAIL)

    assert again.is_success
    assert again.data == first.data
    assert len(harness.audit.events) == events


@pytest.mark.parametrize("merged", [False, True])
async def test_a_link_to_a_missing_or_merged_person_is_refused_and_nothing_changes(harness: PeopleHarness, merged: bool) -> None:
    alice = await _create(harness, ALICE)
    bob = await _create(harness, BOB)
    if merged:
        _merge(harness, bob, alice)
    target_id = bob.id if merged else "00000000-0000-4000-8000-000000000000"
    before = harness.items()

    result = await harness.people.link(CALLER, target_id, SLACK, Provenance.ADMIN)

    assert result.status is OperationStatus.NOT_FOUND
    assert harness.items() == before
    assert _actions(harness)[-1] == ("people.link.create", AuditOutcome.REFUSED, ErrorCode.NOT_FOUND)


async def test_an_unlinked_account_resolves_to_no_one_and_its_link_stays_as_history(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    assert (await harness.people.link(CALLER, alice.id, SLACK, Provenance.SSO_EMAIL)).is_success

    result = await harness.people.unlink(CALLER, alice.id, SLACK, Provenance.ADMIN)

    assert result.is_success
    assert (await harness.people.person_for(SLACK)).data is None
    assert [link.target for link in (await harness.people.links(alice.id)).data or ()] == [ALICE]
    stored = harness.records.get(harness.table, {"pk": f"person#{alice.id}", "sk": "account#slack#T0001#U0001"})
    assert stored.data is not None and stored.data["removed_provenance"] == "admin"
    assert _actions(harness)[-1] == ("people.link.remove", AuditOutcome.APPLIED, None)


async def test_a_freed_account_can_be_linked_to_another_person(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    bob = await _create(harness, BOB)
    assert (await harness.people.link(CALLER, alice.id, SLACK, Provenance.SSO_EMAIL)).is_success
    assert (await harness.people.unlink(CALLER, alice.id, SLACK, Provenance.ADMIN)).is_success

    result = await harness.people.link(CALLER, bob.id, SLACK, Provenance.ADMIN)

    assert result.is_success
    assert (await harness.people.person_for(SLACK)).data == bob


async def test_unlinking_what_the_person_does_not_hold_is_refused_and_nothing_changes(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    bob = await _create(harness, BOB)
    assert (await harness.people.link(CALLER, alice.id, SLACK, Provenance.SSO_EMAIL)).is_success
    before = harness.items()

    by_other = await harness.people.unlink(CALLER, bob.id, SLACK, Provenance.ADMIN)
    never_linked = await harness.people.unlink(CALLER, bob.id, Account("slack", "T0001", "U0404"), Provenance.ADMIN)

    assert by_other.status is OperationStatus.NOT_FOUND
    assert never_linked.status is OperationStatus.NOT_FOUND
    assert harness.items() == before
    assert _actions(harness)[-2:] == [
        ("people.link.remove", AuditOutcome.REFUSED, ErrorCode.NOT_FOUND),
        ("people.link.remove", AuditOutcome.REFUSED, ErrorCode.NOT_FOUND),
    ]


async def test_a_merged_person_resolves_to_its_survivor(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    bob = await _create(harness, BOB)
    _merge(harness, bob, alice)

    assert (await harness.people.get_person(bob.id)).data == alice
    assert (await harness.people.person_for(BOB)).data == alice


async def test_merged_people_that_form_a_cycle_are_unreadable(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    bob = await _create(harness, BOB)
    _merge(harness, bob, alice)
    _merge(harness, alice, bob)

    result = await harness.people.get_person(bob.id)

    assert result.error_code == ErrorCode.PERSON_RECORD_UNREADABLE


async def test_a_chain_of_merges_longer_than_the_bound_is_unreadable(short_chain: PeopleHarness) -> None:
    alice = await _create(short_chain, ALICE)
    bob = await _create(short_chain, BOB)
    carol = await _create(short_chain, CAROL)
    _merge(short_chain, carol, bob)
    _merge(short_chain, bob, alice)

    assert (await short_chain.people.get_person(bob.id)).data == alice
    assert (await short_chain.people.get_person(carol.id)).error_code == ErrorCode.PERSON_RECORD_UNREADABLE


async def test_an_unknown_person_or_target_resolves_to_no_one(harness: PeopleHarness) -> None:
    assert (await harness.people.get_person("00000000-0000-4000-8000-000000000000")).data is None
    assert (await harness.people.get_person("not-a-person-id")).data is None
    assert (await harness.people.person_for(SLACK)).data is None
    assert (await harness.people.links("00000000-0000-4000-8000-000000000000")).data == ()
