"""Contract tests for the people store's account writes, over the in-memory and the DynamoDB records stores.

The Slack import saves unlinked account claims with their attributes, turns them inactive and back,
links one by sso_email with its evidence, and flags and unflags that link. The assertions read back
through the store (``accounts_in``, ``person_for``, ``links``), the records store's items and the
in-memory audit trail: a saved claim holds no person, a link keeps the attributes, a claim another
person holds refuses the link and changes nothing, and a flag sits on the claim, the link and one
flag item; clearing it removes the reason from the claim and the link and marks the item cleared.
"""

import pytest

from capabilities.audit.api import AuditCaller, AuditOutcome, AuditSurface
from capabilities.people.api import Account, Identity, IdentityProvider, Person, Profile, Provenance
from capabilities.people.domain import AccountState, EmailKeyer, FlagReason, LinkEvidence, Platform, SlackMembership
from contracts.operations.codes import ErrorCode
from contracts.security import ActorKind, ActorReference
from tests.integration.capabilities.people.conftest import PeopleHarness

pytestmark = pytest.mark.integration

KEYER = EmailKeyer.from_secret("a-test-email-key-secret-of-32-chars!")

CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="urn:sre-bot:test", subject="people-import"),
    surface=AuditSurface.JOB,
)
TEAM = "T0001"
ALICE = Identity(IdentityProvider.GOOGLE, "C0123abc", "100000000000000000001")
BOB = Identity(IdentityProvider.GOOGLE, "C0123abc", "100000000000000000002")
SLACK_ALICE = Account.slack(TEAM, "U0001")
KEY = KEYER.of("alice@example.test")
assert KEY is not None
EVIDENCE = LinkEvidence(account_key=KEY.value, identity_key=KEY.value)


async def _person(harness: PeopleHarness, identity: Identity) -> Person:
    result = await harness.people.create_person(CALLER, identity, Profile(display_name="Alice", email="alice@example.test"))
    assert result.is_success and result.data is not None
    return result.data


async def _save(harness: PeopleHarness, *, active: bool = True, display_name: str = "Alice") -> None:
    known = await harness.people.accounts_in(Platform.SLACK, TEAM, max_items=10)
    assert known.is_success
    state = next((s for s in known.data or () if s.account == SLACK_ALICE), None)
    saved = await harness.people.save_account(
        SLACK_ALICE,
        display_name=display_name,
        email="alice@example.test",
        membership=SlackMembership.MEMBER,
        active=active,
        known=state,
    )
    assert saved.is_success


async def _state(harness: PeopleHarness) -> AccountState:
    read = await harness.people.accounts_in(Platform.SLACK, TEAM, max_items=10)
    assert read.is_success
    (state,) = read.data or ()
    return state


async def test_a_saved_account_is_unlinked_with_its_attributes_and_turns_inactive_and_back(harness: PeopleHarness) -> None:
    await _save(harness)
    created = await _state(harness)

    await _save(harness, active=False)
    inactive = await _state(harness)
    await _save(harness, display_name="Alice B")
    back = await _state(harness)

    assert (created.person_id, created.active, created.display_name, created.membership) == (
        None,
        True,
        "Alice",
        SlackMembership.MEMBER,
    )
    assert inactive.active is False
    assert (back.active, back.display_name) == (True, "Alice B")
    unlinked = await harness.people.person_for(SLACK_ALICE)
    assert unlinked.is_success and unlinked.data is None
    assert harness.audit.events == []


async def test_an_sso_email_link_holds_the_claim_with_its_evidence_and_keeps_the_attributes(harness: PeopleHarness) -> None:
    alice = await _person(harness, ALICE)
    await _save(harness)

    linked = await harness.people.link_sso_email(CALLER, alice.id, SLACK_ALICE, EVIDENCE)

    assert linked.is_success and linked.data is not None
    assert linked.data.provenance is Provenance.SSO_EMAIL
    state = await _state(harness)
    assert (state.person_id, state.display_name, state.provenance, state.evidence) == (
        alice.id,
        "Alice",
        Provenance.SSO_EMAIL,
        EVIDENCE,
    )
    assert (await harness.people.person_for(SLACK_ALICE)).data == alice
    assert [(e.action, e.outcome) for e in harness.audit.events][-1] == ("people.link.create", AuditOutcome.APPLIED)


async def test_a_claim_another_person_holds_refuses_the_link_and_changes_nothing(harness: PeopleHarness) -> None:
    alice = await _person(harness, ALICE)
    bob = await _person(harness, BOB)
    await _save(harness)
    assert (await harness.people.link_sso_email(CALLER, alice.id, SLACK_ALICE, EVIDENCE)).is_success
    before = harness.items()

    refused = await harness.people.link_sso_email(CALLER, bob.id, SLACK_ALICE, EVIDENCE)

    assert refused.error_code == ErrorCode.ALREADY_CLAIMED
    assert harness.items() == before


async def test_a_flag_sits_on_the_claim_the_link_and_one_flag_item_and_clears_from_the_link_and_claim(
    harness: PeopleHarness,
) -> None:
    alice = await _person(harness, ALICE)
    await _save(harness)
    assert (await harness.people.link_sso_email(CALLER, alice.id, SLACK_ALICE, EVIDENCE)).is_success

    flagged = await harness.people.flag_link(CALLER, alice.id, SLACK_ALICE, FlagReason.EVIDENCE_DIVERGED)

    assert flagged.is_success
    assert (await _state(harness)).flag_reason is FlagReason.EVIDENCE_DIVERGED
    (link,) = [link for link in (await harness.people.links(alice.id)).data or () if link.target == SLACK_ALICE]
    assert link.flag_reason is FlagReason.EVIDENCE_DIVERGED
    assert sum(1 for item in harness.items() if item["pk"] == "flag#link") == 1
    assert (await harness.people.person_for(SLACK_ALICE)).data == alice

    cleared = await harness.people.unflag_link(CALLER, alice.id, SLACK_ALICE)

    assert cleared.is_success
    assert (await _state(harness)).flag_reason is None
    (listed,) = [item for item in harness.items() if item["pk"] == "flag#link"]
    assert "flag_reason" not in listed and "cleared_at" in listed
    assert [e.action for e in harness.audit.events][-2:] == ["people.link.flag", "people.link.unflag"]


async def test_an_admin_link_on_an_imported_account_keeps_its_attributes(harness: PeopleHarness) -> None:
    alice = await _person(harness, ALICE)
    await _save(harness)

    linked = await harness.people.link(CALLER, alice.id, SLACK_ALICE, Provenance.ADMIN)

    assert linked.is_success
    state = await _state(harness)
    assert (state.person_id, state.display_name, state.email) == (alice.id, "Alice", "alice@example.test")


async def test_an_account_update_from_a_stale_read_conflicts_and_keeps_the_newer_attributes(harness: PeopleHarness) -> None:
    await _save(harness)
    stale = await _state(harness)
    await _save(harness, display_name="Alice B")
    before = harness.items()

    late = await harness.people.save_account(
        SLACK_ALICE, display_name="Alice", email=None, membership=SlackMembership.MEMBER, active=False, known=stale
    )

    assert late.error_code == ErrorCode.WRITE_CONFLICT
    assert harness.items() == before
