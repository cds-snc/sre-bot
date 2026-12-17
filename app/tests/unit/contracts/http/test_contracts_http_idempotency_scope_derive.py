"""The claim key scopes an Idempotency-Key to its caller and route, and the fingerprint ignores formatting.

Pure-function tests. Two callers, or two routes, sending the same key get
different claim keys, and field boundaries are hashed unambiguously; neither the raw key nor the caller's subject appears in
the claim key, which the store and its logs hold. The fingerprint is stable
across key order and changes with any value.
"""

import pytest

from contracts.http.idempotency import request_fingerprint, scoped_claim_key
from contracts.security.actor import ActorKind, ActorReference

pytestmark = pytest.mark.unit

ALICE = ActorReference(ActorKind.USER, "https://backstage.example", "user:default/alice")
BOB = ActorReference(ActorKind.USER, "https://backstage.example", "user:default/bob")
KEY = "8e03978e-40d5-43e8-bc93-6894a57f9324"


def test_the_same_caller_route_and_key_give_the_same_claim_key() -> None:
    assert scoped_claim_key(ALICE, "incidents.declare", KEY) == scoped_claim_key(ALICE, "incidents.declare", KEY)


def test_another_caller_or_route_never_matches() -> None:
    base = scoped_claim_key(ALICE, "incidents.declare", KEY)

    assert scoped_claim_key(BOB, "incidents.declare", KEY) != base
    assert scoped_claim_key(ALICE, "incidents.update", KEY) != base


def test_another_issuer_with_the_same_subject_never_matches() -> None:
    other_issuer = ActorReference(ActorKind.USER, "https://other.example", "user:default/alice")

    assert scoped_claim_key(other_issuer, "incidents.declare", KEY) != scoped_claim_key(ALICE, "incidents.declare", KEY)


def test_fields_that_share_a_separator_character_never_collide() -> None:
    """Field boundaries are part of the hash, so moving text across a boundary changes the claim key."""
    split_in_issuer = ActorReference(ActorKind.USER, "https://a.example\x1fuser", "alice")
    split_in_subject = ActorReference(ActorKind.USER, "https://a.example", "user\x1falice")

    assert scoped_claim_key(split_in_issuer, "incidents.declare", KEY) != scoped_claim_key(
        split_in_subject, "incidents.declare", KEY
    )


def test_the_claim_key_names_its_route_and_holds_neither_the_key_nor_the_caller() -> None:
    claim_key = scoped_claim_key(ALICE, "incidents.declare", KEY)

    assert claim_key.startswith("http:incidents.declare:")
    assert KEY not in claim_key
    assert "alice" not in claim_key


def test_the_fingerprint_ignores_key_order_and_follows_every_value() -> None:
    first = request_fingerprint({"title": "Outage", "severity": "SEV1", "tags": ["a", "b"]})

    assert request_fingerprint({"tags": ["a", "b"], "severity": "SEV1", "title": "Outage"}) == first
    assert request_fingerprint({"title": "Outage", "severity": "SEV2", "tags": ["a", "b"]}) != first
    assert request_fingerprint({"title": "Outage", "severity": "SEV1", "tags": ["b", "a"]}) != first
    assert len(first) == 64
