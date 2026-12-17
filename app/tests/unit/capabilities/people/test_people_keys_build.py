"""Behavior tests for how the people store keys its items.

Keys are built from opaque ids only: an identity by provider, tenant and subject, an account by
platform, tenant and account id, and a person by its app-generated id. A delimiter or escape
character inside a part is encoded so two different identities never share a key, the encoded
form round-trips, and a key past the table's byte limits is refused before any write.
"""

import uuid

import pytest

from capabilities.people import store as keys
from capabilities.people.api import Account, Identity, IdentityProvider

pytestmark = pytest.mark.unit

PERSON = str(uuid.uuid4())


def test_a_person_lives_in_its_own_partition() -> None:
    assert keys.person_key(PERSON) == {"pk": f"person#{PERSON}", "sk": "person"}


def test_an_identity_is_claimed_in_its_tenant_partition_and_linked_in_the_person_partition() -> None:
    identity = Identity(IdentityProvider.GOOGLE, "C0123abc", "1048576")

    assert keys.claim_key(identity) == {"pk": "identity#google#C0123abc", "sk": "1048576"}
    assert keys.link_sort(identity) == "identity#google#C0123abc#1048576"


def test_an_account_is_claimed_in_its_platform_tenant_partition() -> None:
    account = Account("slack", "T0001", "U0001")

    assert keys.claim_key(account) == {"pk": "account#slack#T0001", "sk": "U0001"}
    assert keys.link_sort(account) == "account#slack#T0001#U0001"


def test_a_delimiter_or_escape_inside_a_part_is_encoded_and_round_trips() -> None:
    tricky = Identity(IdentityProvider.ENTRA, "ten#ant", "sub%23ject")
    plain = Identity(IdentityProvider.ENTRA, "ten", "ant#sub#ject")

    assert keys.link_sort(tricky) == "identity#entra#ten%23ant#sub%2523ject"
    assert keys.link_sort(tricky) != keys.link_sort(plain)
    assert keys.parse_link_sort(keys.link_sort(tricky)) == tricky
    assert keys.parse_link_sort(keys.link_sort(plain)) == plain


def test_an_account_link_round_trips() -> None:
    account = Account("backstage", "https://backstage.test.invalid", "user:default/some#one")

    assert keys.parse_link_sort(keys.link_sort(account)) == account


@pytest.mark.parametrize("sort", ["person", "home#chat", "identity#okta#t#s", "account#irc#t#a", "identity#google#t"])
def test_a_sort_key_that_is_not_a_known_link_reads_as_none(sort: str) -> None:
    assert keys.parse_link_sort(sort) is None


def test_an_account_without_a_tenant_or_on_an_unknown_platform_has_no_key() -> None:
    with pytest.raises(ValueError, match="tenant"):
        keys.claim_key(Account("slack", None, "U0001"))
    with pytest.raises(ValueError):
        keys.link_sort(Account("irc", "net", "nick"))


def test_a_sort_key_at_the_byte_limit_is_accepted_and_one_byte_more_is_refused() -> None:
    prefix = len("identity#google#t#")
    at_limit = Identity(IdentityProvider.GOOGLE, "t", "s" * (keys.MAX_SORT_BYTES - prefix))

    assert len(keys.link_sort(at_limit).encode()) == keys.MAX_SORT_BYTES
    with pytest.raises(ValueError, match="1024"):
        keys.link_sort(Identity(IdentityProvider.GOOGLE, "t", "s" * (keys.MAX_SORT_BYTES - prefix + 1)))


def test_a_partition_key_past_its_byte_limit_is_refused() -> None:
    with pytest.raises(ValueError, match="2048"):
        keys.claim_key(Identity(IdentityProvider.GOOGLE, "t" * keys.MAX_PARTITION_BYTES, "s"))
