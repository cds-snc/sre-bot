"""Contract tests for the people store's reads and writes behind Backstage caller linking, over both records stores.

An identity's email key finds it through the keys-only ``by_email_key`` index, re-read by key so
the answer carries its holder and IdP state; identities of another tenant sharing the key are left
out. A Backstage account claim is created once, holding no email, name or membership, then linked
by sso_email with its evidence, and its last-seen time moves forward. Assertions read back through
the store and the records store's items.
"""

import pytest

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.people.api import Account, Identity, IdentityProvider, Person, Platform, Profile, Provenance
from capabilities.people.domain import LinkEvidence
from contracts.security import ActorKind, ActorReference
from tests.integration.capabilities.people.conftest import KEYER, PeopleHarness

pytestmark = pytest.mark.integration

CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="urn:sre-bot:test", subject="people-import"),
    surface=AuditSurface.JOB,
)
TENANT = "C0123abc"
ALICE = Identity(IdentityProvider.GOOGLE, TENANT, "100000000000000000001")
ELSEWHERE = Identity(IdentityProvider.GOOGLE, "C0999zzz", "100000000000000000009")
ISSUER = "https://backstage.example.test"
BACKSTAGE_ALICE = Account(Platform.BACKSTAGE.value, ISSUER, "user:default/alice")
KEY = KEYER.of("alice@example.test")
assert KEY is not None


async def _person(harness: PeopleHarness, identity: Identity, email: str = "alice@example.test") -> Person:
    result = await harness.people.create_person(CALLER, identity, Profile(display_name="Alice", email=email))
    assert result.is_success and result.data is not None
    return result.data


async def test_an_email_key_finds_the_tenants_identity_with_its_holder(harness: PeopleHarness) -> None:
    alice = await _person(harness, ALICE)
    await _person(harness, ELSEWHERE)

    found = await harness.people.identities_with_email_key(KEY, IdentityProvider.GOOGLE, TENANT)

    assert found.is_success and found.data is not None
    (state,) = found.data
    assert (state.identity, state.person_id, state.active, state.email_key) == (ALICE, alice.id, True, KEY.value)


async def test_an_unknown_email_key_finds_nothing(harness: PeopleHarness) -> None:
    await _person(harness, ALICE)
    other = KEYER.of("bob@example.test")
    assert other is not None

    found = await harness.people.identities_with_email_key(other, IdentityProvider.GOOGLE, TENANT)

    assert found.is_success and found.data == ()


async def test_a_backstage_account_claim_is_created_once_without_personal_attributes(harness: PeopleHarness) -> None:
    first = await harness.people.create_account_claim(BACKSTAGE_ALICE)
    second = await harness.people.create_account_claim(BACKSTAGE_ALICE)
    read = await harness.people.account_claim(BACKSTAGE_ALICE)

    assert (first.data, second.data) == (True, False)
    assert read.is_success and read.data is not None
    assert (read.data.account, read.data.person_id, read.data.seen_at is not None) == (BACKSTAGE_ALICE, None, True)
    (item,) = harness.items()
    assert not {"email", "display_name", "membership", "email_key"} & set(item)


async def test_an_absent_account_claim_reads_as_none(harness: PeopleHarness) -> None:
    read = await harness.people.account_claim(BACKSTAGE_ALICE)

    assert read.is_success and read.data is None


async def test_a_backstage_claim_links_by_sso_email_with_its_evidence(harness: PeopleHarness) -> None:
    alice = await _person(harness, ALICE)
    await harness.people.create_account_claim(BACKSTAGE_ALICE)
    evidence = LinkEvidence(account_key=KEY.value, identity_key=KEY.value)

    linked = await harness.people.link_sso_email(CALLER, alice.id, BACKSTAGE_ALICE, evidence)
    read = await harness.people.account_claim(BACKSTAGE_ALICE)

    assert linked.is_success
    assert read.data is not None
    assert (read.data.person_id, read.data.provenance, read.data.evidence) == (alice.id, Provenance.SSO_EMAIL, evidence)


async def test_marking_an_account_seen_moves_its_last_seen_time(harness: PeopleHarness) -> None:
    await harness.people.create_account_claim(BACKSTAGE_ALICE)
    before = await harness.people.account_claim(BACKSTAGE_ALICE)
    assert before.data is not None

    marked = await harness.people.mark_account_seen(BACKSTAGE_ALICE, "2999-01-01T00:00:00+00:00")
    after = await harness.people.account_claim(BACKSTAGE_ALICE)

    assert marked.is_success
    assert after.data is not None and after.data.seen_at == "2999-01-01T00:00:00+00:00"
