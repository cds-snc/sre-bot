"""Keys of the people table: the item key layout and the builders and parser of its keys."""

from urllib.parse import unquote

from capabilities.people.api import (
    Account,
    Identity,
    IdentityProvider,
    LinkTarget,
    Platform,
)

# Keys of the people table: every item's ``pk`` and ``sk``, built from opaque ids only.
#
# A person's item, links and (later) homes share the partition ``person#<id>``; each identity is
# claimed under ``identity#<idp>#<tenant>`` and each account under ``account#<platform>#<tenant>``, with
# the subject or account id as the sort key. A part is percent-encoded for ``%`` and ``#``, so a
# delimiter inside a tenant or subject cannot make two targets share a key, and an encoded key past
# the table's byte limits is refused before any write.
PARTITION = "pk"
SORT = "sk"
PERSON_SORT = "person"
IDENTITY_PREFIX = "identity"
ACCOUNT_PREFIX = "account"
SEPARATOR = "#"

# DynamoDB's key size limits in UTF-8 bytes, the lowest the records contract's stores share.
MAX_PARTITION_BYTES = 2048
MAX_SORT_BYTES = 1024


def _part(value: str) -> str:
    if not value:
        raise ValueError("a key part is never empty")
    return value.replace("%", "%25").replace(SEPARATOR, "%23")


def _join(*parts: str) -> str:
    return SEPARATOR.join(parts)


def _checked(partition: str, sort: str) -> dict[str, str]:
    if len(partition.encode()) > MAX_PARTITION_BYTES:
        raise ValueError(f"a people partition key holds at most {MAX_PARTITION_BYTES} bytes")
    if len(sort.encode()) > MAX_SORT_BYTES:
        raise ValueError(f"a people sort key holds at most {MAX_SORT_BYTES} bytes")
    return {PARTITION: partition, SORT: sort}


def person_partition(person_id: str) -> str:
    """The partition holding a person's item and links."""
    return _join("person", _part(person_id))


def person_key(person_id: str) -> dict[str, str]:
    """The key of a person's own item."""
    return _checked(person_partition(person_id), PERSON_SORT)


def _parts(target: LinkTarget) -> tuple[str, str, str, str]:
    """The target's prefix, provider or platform, tenant and id, unencoded."""
    if isinstance(target, Identity):
        return IDENTITY_PREFIX, target.idp.value, target.tenant, target.subject
    if target.tenant is None:
        raise ValueError("an account needs its tenant to be claimed or linked")
    return ACCOUNT_PREFIX, Platform(target.platform).value, target.tenant, target.account_id


def link_sort(target: LinkTarget) -> str:
    """The sort key of a person's link to ``target``, under the person's partition."""
    prefix, source, tenant, value = _parts(target)
    sort = _join(prefix, source, _part(tenant), _part(value))
    _checked("", sort)
    return sort


def link_key(person_id: str, target: LinkTarget) -> dict[str, str]:
    """The key of a person's link to ``target``."""
    return _checked(person_partition(person_id), link_sort(target))


def claim_key(target: LinkTarget) -> dict[str, str]:
    """The key of the item that says which person, if any, holds ``target``."""
    prefix, source, tenant, value = _parts(target)
    return _checked(_join(prefix, source, _part(tenant)), _part(value))


def parse_link_sort(sort: str) -> LinkTarget | None:
    """The target a link sort key names; ``None`` for any other item or an unknown provider or platform."""
    parts = sort.split(SEPARATOR)
    if len(parts) != 4 or not all(parts):
        return None
    prefix, source, tenant, value = parts
    if prefix == IDENTITY_PREFIX and source in IdentityProvider:
        return Identity(IdentityProvider(source), unquote(tenant), unquote(value))
    if prefix == ACCOUNT_PREFIX and source in Platform:
        return Account(source, unquote(tenant), unquote(value))
    return None
