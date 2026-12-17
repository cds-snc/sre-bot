"""Behavior tests for the people capability's domain types.

Each type is built directly, with no store, so a test shows which values a person, an identity,
an account or a link accepts and which it refuses at construction.
"""

import uuid
from datetime import UTC, datetime

import pytest

from capabilities.people.api import (
    Account,
    Identity,
    IdentityProvider,
    Link,
    Person,
    PersonStatus,
    Profile,
    Provenance,
)

pytestmark = pytest.mark.unit

WHEN = datetime(2026, 12, 17, tzinfo=UTC)
GOOGLE = Identity(IdentityProvider.GOOGLE, "C0123abc", "104857600123456789012")


def _person(**overrides: object) -> Person:
    values: dict[str, object] = {
        "id": str(uuid.uuid4()),
        "status": PersonStatus.ACTIVE,
        "primary_identity": GOOGLE,
        "profile": Profile(display_name="Someone", email="someone@example.test"),
        "created_at": WHEN,
    }
    values.update(overrides)
    return Person(**values)  # type: ignore[arg-type]


def test_an_identity_takes_its_provider_from_a_known_name() -> None:
    assert Identity("entra", "tid-1", "oid-1").idp is IdentityProvider.ENTRA  # type: ignore[arg-type]


@pytest.mark.parametrize(("idp", "tenant", "subject"), [("okta", "t", "s"), ("google", "", "s"), ("google", "t", "")])
def test_an_identity_refuses_an_unknown_provider_or_an_empty_part(idp: str, tenant: str, subject: str) -> None:
    with pytest.raises(ValueError):
        Identity(idp, tenant, subject)  # type: ignore[arg-type]


def test_the_provenance_values_include_verified_for_joins() -> None:
    assert {value.value for value in Provenance} == {"idp", "idp_subject", "sso_email", "admin", "verified"}


def test_a_person_id_is_a_canonical_uuid() -> None:
    with pytest.raises(ValueError):
        _person(id="someone@example.test")
    with pytest.raises(ValueError):
        _person(id=str(uuid.uuid4()).upper())


def test_a_tombstone_points_to_another_person() -> None:
    survivor = str(uuid.uuid4())

    assert _person(merged_into=survivor).merged_into == survivor
    with pytest.raises(ValueError):
        _person(merged_into="not-a-person")


def test_a_person_never_points_to_itself() -> None:
    same = str(uuid.uuid4())

    with pytest.raises(ValueError):
        _person(id=same, merged_into=same)


def test_a_person_needs_an_aware_creation_time() -> None:
    with pytest.raises(ValueError):
        _person(created_at=datetime(2026, 12, 17))  # noqa: DTZ001 - the naive value under test


def test_a_link_holds_its_target_and_provenance() -> None:
    link = Link(target=Account("slack", "T0001", "U0001"), provenance=Provenance.SSO_EMAIL, linked_at=WHEN)

    assert link.target == Account("slack", "T0001", "U0001")
    assert link.provenance is Provenance.SSO_EMAIL
