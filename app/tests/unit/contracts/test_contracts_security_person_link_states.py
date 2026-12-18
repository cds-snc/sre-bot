"""The person link an actor reference carries: linked, inactive, unlinked or unresolved, with why.

Pure value tests, no stubs. A reference starts unresolved because resolution is off, so a consumer
that grants by person denies it by default; only a linked state names an active person, an inactive
one keeps the id for display and audit, a flagged link keeps its id but names no active person
until SRE resolves the flag, and the link never takes part in equality, hashing or the
rate-limit key, which stay (kind, issuer, subject).
"""

import dataclasses

import pytest

from contracts.security import ActorKind, ActorReference, PersonLink, PersonLinkState, UnresolvedReason

pytestmark = pytest.mark.unit

_ISSUER = "https://backstage.test.invalid/api/auth"
_PERSON = "00000000-0000-4000-8000-000000000001"


def test_a_reference_starts_unresolved_because_resolution_is_off() -> None:
    actor = ActorReference(ActorKind.USER, _ISSUER, "user:default/test.person")

    assert actor.person == PersonLink.unresolved(UnresolvedReason.DISABLED)
    assert actor.person.active_person_id is None


def test_only_a_linked_state_names_an_active_person() -> None:
    assert PersonLink.linked(_PERSON).active_person_id == _PERSON
    assert PersonLink.inactive(_PERSON).active_person_id is None
    assert PersonLink.inactive(_PERSON).person_id == _PERSON
    assert PersonLink.unlinked().active_person_id is None
    assert PersonLink.unresolved(UnresolvedReason.ERROR).active_person_id is None


def test_a_flagged_link_keeps_its_person_but_names_no_active_person() -> None:
    flagged = PersonLink.linked(_PERSON, flagged=True)

    assert flagged.state is PersonLinkState.LINKED and flagged.person_id == _PERSON
    assert flagged.active_person_id is None
    assert PersonLink.inactive(_PERSON, flagged=True).active_person_id is None
    assert PersonLink.linked(_PERSON).flagged is False


@pytest.mark.parametrize(
    "state",
    [PersonLinkState.UNLINKED, PersonLinkState.UNRESOLVED],
)
def test_only_a_link_to_a_person_can_be_flagged(state: PersonLinkState) -> None:
    reason = UnresolvedReason.ERROR if state is PersonLinkState.UNRESOLVED else None

    with pytest.raises(ValueError):
        PersonLink(state, None, reason, flagged=True)


def test_equality_and_hash_ignore_the_person_link() -> None:
    unresolved = ActorReference(ActorKind.USER, _ISSUER, "user:default/test.person")
    linked = dataclasses.replace(unresolved, person=PersonLink.linked(_PERSON))

    assert linked == unresolved and hash(linked) == hash(unresolved)
    assert linked.identity == unresolved.identity


@pytest.mark.parametrize(
    ("state", "person_id", "reason"),
    [
        (PersonLinkState.LINKED, None, None),
        (PersonLinkState.INACTIVE, None, None),
        (PersonLinkState.UNLINKED, _PERSON, None),
        (PersonLinkState.UNRESOLVED, None, None),
        (PersonLinkState.UNRESOLVED, _PERSON, UnresolvedReason.ERROR),
        (PersonLinkState.LINKED, _PERSON, UnresolvedReason.ERROR),
    ],
)
def test_a_state_with_a_missing_or_stray_person_or_reason_is_refused(
    state: PersonLinkState, person_id: str | None, reason: UnresolvedReason | None
) -> None:
    with pytest.raises(ValueError):
        PersonLink(state, person_id, reason)


def test_an_unverified_email_claim_is_carried_as_said_and_ignored_by_equality() -> None:
    plain = ActorReference(ActorKind.USER, _ISSUER, "user:default/test.person", "test.person@example.invalid")
    unverified = dataclasses.replace(plain, email_verified=False)

    assert plain.email_verified is None and unverified.email_verified is False
    assert plain == unverified
