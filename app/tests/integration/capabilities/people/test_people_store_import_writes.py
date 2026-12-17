"""Contract tests for the people store's import writes, over the in-memory and the DynamoDB records stores.

An IdP import lists a tenant's identity claims with their state, turns an identity inactive or
active again, and refreshes the profile its primary identity supplies. The assertions read back
through the store, the records store's items and the in-memory audit trail: a person goes inactive
only when no identity of theirs stays active, keeps its id and links, comes back on reactivation,
and a refresh audits which attributes changed without their values.
"""

from typing import Any

import pytest

from capabilities.audit.api import AuditCaller, AuditOutcome, AuditSurface
from capabilities.people.api import Identity, IdentityProvider, Person, PersonStatus, Profile, Provenance
from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from contracts.records import RemoveAttribute, SetAttribute
from contracts.security import ActorKind, ActorReference
from tests.integration.capabilities.people.conftest import PeopleHarness

pytestmark = pytest.mark.integration

CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="urn:sre-bot:test", subject="people-import"),
    surface=AuditSurface.JOB,
)
TENANT = "C0123abc"
ALICE = Identity(IdentityProvider.GOOGLE, TENANT, "100000000000000000001")
BOB = Identity(IdentityProvider.GOOGLE, TENANT, "100000000000000000002")
ELSEWHERE = Identity(IdentityProvider.GOOGLE, "C0999zzz", "100000000000000000009")
ALICE_ENTRA = Identity(IdentityProvider.ENTRA, "tid-1", "oid-1")
PROFILE = Profile(display_name="Alice A", email="alice@example.test")


async def _create(harness: PeopleHarness, identity: Identity, fingerprint: str | None = None) -> Person:
    result = await harness.people.create_person(CALLER, identity, PROFILE, fingerprint=fingerprint)
    assert result.is_success and result.data is not None
    return result.data


def _actions(harness: PeopleHarness) -> list[tuple[str, AuditOutcome]]:
    return [(event.action, event.outcome) for event in harness.audit.events]


async def test_a_tenant_s_identities_list_with_their_person_state_and_fingerprint(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE, fingerprint="v1:abc")
    bob = await _create(harness, BOB)
    await _create(harness, ELSEWHERE)

    listed = await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)

    assert listed.is_success
    states = {state.identity: state for state in listed.data or ()}
    assert set(states) == {ALICE, BOB}
    assert (states[ALICE].person_id, states[ALICE].active, states[ALICE].fingerprint) == (alice.id, True, "v1:abc")
    assert (states[BOB].person_id, states[BOB].fingerprint) == (bob.id, None)


async def test_listing_more_identities_than_expected_fails_instead_of_truncating(harness: PeopleHarness) -> None:
    await _create(harness, ALICE)
    await _create(harness, BOB)

    listed = await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=1)

    assert listed.status is OperationStatus.PERMANENT_ERROR
    assert listed.error_code == ErrorCode.PEOPLE_IDENTITIES_LIMIT_EXCEEDED


async def test_an_inactive_identity_makes_its_only_person_inactive_and_keeps_the_person_and_links(
    harness: PeopleHarness,
) -> None:
    alice = await _create(harness, ALICE)

    result = await harness.people.set_identity_active(CALLER, ALICE, active=False, reason="suspended")

    assert result.data is PersonStatus.INACTIVE
    person = (await harness.people.person_for(ALICE)).data
    assert person is not None and person.id == alice.id
    assert person.status is PersonStatus.INACTIVE and person.inactive_since is not None
    assert [link.target for link in (await harness.people.links(alice.id)).data or ()] == [ALICE]
    (state,) = (await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert state.active is False
    event = harness.audit.events[-1]
    assert (event.action, event.outcome, event.target.id, event.reason) == (
        "people.person.deactivate",
        AuditOutcome.APPLIED,
        alice.id,
        "suspended",
    )


async def test_a_returning_identity_reactivates_the_same_person(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    await harness.people.set_identity_active(CALLER, ALICE, active=False, reason="absent")

    result = await harness.people.set_identity_active(CALLER, ALICE, active=True, reason="listed")

    assert result.data is PersonStatus.ACTIVE
    person = (await harness.people.get_person(alice.id)).data
    assert person is not None and person.status is PersonStatus.ACTIVE and person.inactive_since is None
    (state,) = (await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert state.active is True
    assert _actions(harness)[-1] == ("people.person.reactivate", AuditOutcome.APPLIED)


async def test_a_person_with_another_active_identity_stays_active(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    linked = await harness.people.link(CALLER, alice.id, ALICE_ENTRA, Provenance.ADMIN)
    assert linked.is_success

    result = await harness.people.set_identity_active(CALLER, ALICE, active=False, reason="suspended")

    assert result.data is PersonStatus.ACTIVE
    person = (await harness.people.get_person(alice.id)).data
    assert person is not None and person.status is PersonStatus.ACTIVE
    (state,) = (await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert state.active is False
    assert "people.person.deactivate" not in [action for action, _ in _actions(harness)]


async def test_a_refresh_from_the_primary_identity_writes_the_profile_and_audits_the_changed_names(
    harness: PeopleHarness,
) -> None:
    alice = await _create(harness, ALICE, fingerprint="v1:old")
    manager = await _create(harness, BOB)
    profile = Profile(display_name="Alice A", email="alice.renamed@example.test", manager_id=manager.id)

    result = await harness.people.refresh_profile(CALLER, ALICE, profile, fingerprint="v1:new")

    assert result.data is True
    person = (await harness.people.get_person(alice.id)).data
    assert person is not None and person.profile == profile
    states = {
        s.identity: s for s in (await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    }
    assert states[ALICE].fingerprint == "v1:new"
    event = harness.audit.events[-1]
    assert (event.action, event.target.id, event.reason) == ("people.person.update", alice.id, "changed: email, manager_id")
    assert "renamed" not in (event.reason or "")


async def test_a_refresh_with_the_same_profile_records_only_the_fingerprint(harness: PeopleHarness) -> None:
    await _create(harness, ALICE)
    events_before = len(harness.audit.events)

    result = await harness.people.refresh_profile(CALLER, ALICE, PROFILE, fingerprint="v1:same")

    assert result.data is False
    (state,) = (await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert state.fingerprint == "v1:same"
    assert len(harness.audit.events) == events_before


async def test_a_refresh_from_an_identity_that_is_not_primary_leaves_the_profile(harness: PeopleHarness) -> None:
    alice = await _create(harness, ALICE)
    await harness.people.link(CALLER, alice.id, BOB, Provenance.ADMIN)

    result = await harness.people.refresh_profile(CALLER, BOB, Profile(display_name="Bob B"), fingerprint="v1:bob")

    assert result.data is False
    person = (await harness.people.get_person(alice.id)).data
    assert person is not None and person.profile == PROFILE


async def test_a_refresh_from_a_stale_read_conflicts_and_keeps_the_newer_claim(harness: PeopleHarness) -> None:
    await _create(harness, ALICE, fingerprint="v1:old")
    (stale,) = (await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert (await harness.people.refresh_profile(CALLER, ALICE, PROFILE, fingerprint="v1:newer", known=stale)).is_success
    before = harness.items()

    late = await harness.people.refresh_profile(CALLER, ALICE, PROFILE, fingerprint="v1:late", known=stale)

    assert late.error_code == ErrorCode.WRITE_CONFLICT
    assert harness.items() == before


@pytest.mark.parametrize("write", ["refresh", "deactivate"])
async def test_an_unclaimed_identity_is_not_found(harness: PeopleHarness, write: str) -> None:
    result: OperationResult[Any]
    if write == "refresh":
        result = await harness.people.refresh_profile(CALLER, ALICE, PROFILE, fingerprint="v1:x")
    else:
        result = await harness.people.set_identity_active(CALLER, ALICE, active=False, reason="absent")

    assert result.status is OperationStatus.NOT_FOUND
    assert harness.items() == []


async def test_a_claim_released_between_the_read_and_the_write_changes_nothing(harness: PeopleHarness) -> None:
    """A guard on the claim's holder makes a concurrent release a retryable conflict, audited as failed."""
    alice = await _create(harness, ALICE)
    original_get = harness.records.get
    released = False

    def get_then_release(table, key):  # type: ignore[no-untyped-def]
        nonlocal released
        result = original_get(table, key)
        if key == {"pk": f"person#{alice.id}", "sk": "person"} and not released:
            released = True
            claim = {"pk": f"identity#google#{TENANT}", "sk": ALICE.subject}
            assert harness.records.update(harness.table, claim, [RemoveAttribute("person_id")]).is_success
        return result

    before_person = (await harness.people.get_person(alice.id)).data
    harness.records.get = get_then_release  # type: ignore[method-assign]

    result = await harness.people.set_identity_active(CALLER, ALICE, active=False, reason="suspended")

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert result.error_code == ErrorCode.WRITE_CONFLICT
    assert (await harness.people.get_person(alice.id)).data == before_person
    assert _actions(harness)[-1] == ("people.person.deactivate", AuditOutcome.FAILED)


async def test_another_identity_changing_during_a_deactivation_changes_nothing(harness: PeopleHarness) -> None:
    """The person's status is decided against every other identity's claim, which the write guards as read."""
    alice = await _create(harness, ALICE)
    assert (await harness.people.link(CALLER, alice.id, ALICE_ENTRA, Provenance.ADMIN)).is_success
    entra_claim = {"pk": "identity#entra#tid-1", "sk": "oid-1"}
    original_get = harness.records.get
    changed = False

    def get_then_deactivate_entra(table, key):  # type: ignore[no-untyped-def]
        nonlocal changed
        result = original_get(table, key)
        if dict(key) == entra_claim and not changed:
            changed = True
            assert harness.records.update(harness.table, entra_claim, [SetAttribute("idp_active", False)]).is_success
        return result

    harness.records.get = get_then_deactivate_entra  # type: ignore[method-assign]

    result = await harness.people.set_identity_active(CALLER, ALICE, active=False, reason="suspended")

    assert result.error_code == ErrorCode.WRITE_CONFLICT
    (state,) = (await harness.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert state.active is True
