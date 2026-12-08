"""The actor reference: a frozen value naming a caller by kind, issuer and subject.

Pure value tests, no stubs. Equality and hashing follow the identity (kind,
issuer, subject) and ignore the display email, because an email is display only
and never a key; an empty issuer or subject is refused at construction, so no
caller is ever named by a blank key.
"""

import dataclasses

import pytest

from contracts.security import ActorKind, ActorReference

pytestmark = pytest.mark.unit

_ISSUER = "https://idp.test.invalid/api/auth"


def test_the_identity_is_kind_issuer_and_subject() -> None:
    actor = ActorReference(ActorKind.USER, _ISSUER, "user:default/test.person", "test.person@example.invalid")

    assert actor.identity == (ActorKind.USER, _ISSUER, "user:default/test.person")


def test_equality_and_hash_ignore_the_display_email() -> None:
    with_email = ActorReference(ActorKind.USER, _ISSUER, "user:default/test.person", "old@example.invalid")
    other_email = ActorReference(ActorKind.USER, _ISSUER, "user:default/test.person", "new@example.invalid")
    without_email = ActorReference(ActorKind.USER, _ISSUER, "user:default/test.person")

    assert with_email == other_email == without_email
    assert len({with_email, other_email, without_email}) == 1


def test_a_subject_is_unique_only_within_its_issuer() -> None:
    first = ActorReference(ActorKind.USER, _ISSUER, "same-subject")
    second = ActorReference(ActorKind.USER, "https://other.test.invalid", "same-subject")

    assert first != second


def test_the_kind_is_part_of_the_identity() -> None:
    assert ActorReference(ActorKind.USER, _ISSUER, "s") != ActorReference(ActorKind.MACHINE, _ISSUER, "s")


def test_the_reference_is_frozen() -> None:
    actor = ActorReference(ActorKind.USER, _ISSUER, "user:default/test.person")

    with pytest.raises(dataclasses.FrozenInstanceError):
        actor.subject = "user:default/someone.else"  # type: ignore[misc]


@pytest.mark.parametrize(("issuer", "subject", "field"), [("", "s", "issuer"), (_ISSUER, "", "subject")])
def test_an_empty_issuer_or_subject_is_refused(issuer: str, subject: str, field: str) -> None:
    with pytest.raises(ValueError, match=field):
        ActorReference(ActorKind.USER, issuer, subject)


def test_the_kinds_are_user_and_machine() -> None:
    assert {kind.value for kind in ActorKind} == {"user", "machine"}
