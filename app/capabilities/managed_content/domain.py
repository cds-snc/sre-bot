"""Managed-content domain: a kind's declaration, item keys, retention and versions (decisions/managed-content.md).

A kind is named ``<owner>/<kind>`` as provisioned-content files name theirs: the owner is the
plugin that registers it and the kind its plural kebab name (decisions/provisioned-content.md).
An item lives in a scope (a team, a rotation, or one fixed scope for a kind with none) under an id
unique within the kind. Both are key segments and, on export, a folder and a file name, so they follow
the provisioned-content id pattern (contracts/content) and hold no separator.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from contracts.content import CONTENT_ID_PATTERN, CONTENT_NAME_PATTERN, CONTENT_OWNER_PATTERN, RESERVED_OWNERS
from contracts.security import ActorReference, is_permission_id

# The version key holds six digits, so version order is key order; changing the width breaks it.
VERSION_DIGITS = 6
MAX_VERSION = 10**VERSION_DIGITS - 1

# Top-level names of an exported file's header (decisions/provisioned-content.md, ContentDocument).
FILE_HEADER_FIELDS = frozenset({"kind", "version", "id"})


@dataclass(frozen=True, slots=True)
class ItemKey:
    """An item's scope and id; each a provisioned-content id: lowercase letters, digits, ``_`` or ``-``, up to 64."""

    scope: str
    item_id: str

    def __post_init__(self) -> None:
        for name, value in (("scope", self.scope), ("item_id", self.item_id)):
            if not CONTENT_ID_PATTERN.fullmatch(value):
                raise ValueError(f"{name} {value!r} is not a provisioned-content id: lowercase letters, digits, '_' or '-'")


@dataclass(frozen=True, slots=True)
class KeepVersions:
    """Keep an item's last ``count`` versions; older ones are pruned after each write."""

    count: int

    def __post_init__(self) -> None:
        if self.count < 1:
            raise ValueError("a kind keeps at least its latest version")


@dataclass(frozen=True, slots=True)
class ExpiresAt[T: BaseModel]:
    """Expire an item, and every version of it, at the time ``expires_at`` computes from its body."""

    expires_at: Callable[[T], datetime]


class ObjectAccess(StrEnum):
    """A kind's own answer for a caller without the kind's permission."""

    ALLOWED = "allowed"
    DENIED = "denied"
    HIDDEN = "hidden"


# The effective items of the scope with the change applied, keyed by item id, and the changed id;
# the answer is a refusal reason, or None when the set holds.
type SetCheck[T: BaseModel] = Callable[[Mapping[str, T], str], Awaitable[str | None]]
# The caller, the key, the item as it stands (None when absent) and as proposed (None for a deletion).
type ObjectCheck[T: BaseModel] = Callable[[ActorReference, ItemKey, T | None, T | None], Awaitable[ObjectAccess]]


@dataclass(frozen=True, slots=True)
class ManagedKind[T: BaseModel]:
    """One managed kind: its names, model, permission, retention and the kind's own checks.

    ``owner`` and ``name`` follow the provisioned-content patterns, so an export loads as the kind's
    files. ``entity`` names the audit actions (``<owner>.<entity>.<verb>``, decisions/observability.md).
    ``non_public`` names model fields never exported (organisation-content.md). ``object_check``
    decides for a caller without ``permission`` (self-service); without one, such a caller is
    refused by the authorizer alone. ``set_check`` sees the scope with the change applied.
    """

    owner: str
    name: str
    entity: str
    model: type[T]
    schema_version: int
    permission: str
    retention: KeepVersions | ExpiresAt[T]
    non_public: frozenset[str] = frozenset()
    set_check: SetCheck[T] | None = field(default=None, compare=False)
    object_check: ObjectCheck[T] | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        if not CONTENT_OWNER_PATTERN.fullmatch(self.owner) or self.owner in RESERVED_OWNERS:
            raise ValueError(f"owner {self.owner!r} is not a plugin name the content root accepts")
        if not CONTENT_NAME_PATTERN.fullmatch(self.name):
            raise ValueError(f"name {self.name!r} is not a plural kebab-case kind name")
        if not is_permission_id(f"{self.owner}.{self.entity}.restore"):
            raise ValueError(f"entity {self.entity!r} does not make a dotted audit action")
        if not is_permission_id(self.permission):
            raise ValueError(f"permission {self.permission!r} is not a dotted permission id")
        if self.schema_version < 1:
            raise ValueError("schema_version starts at 1")
        clashes = FILE_HEADER_FIELDS & set(self.model.model_fields)
        if clashes:
            raise ValueError(f"model fields {sorted(clashes)} collide with an exported file's header")
        unknown = self.non_public - set(self.model.model_fields)
        if unknown:
            raise ValueError(f"non_public names fields the model does not have: {sorted(unknown)}")

    @property
    def kind_id(self) -> str:
        """``<owner>/<kind>``."""
        return f"{self.owner}/{self.name}"

    @property
    def expiring(self) -> bool:
        """Whether the kind expires items by time, which stores it in the expiring table."""
        return isinstance(self.retention, ExpiresAt)

    def action(self, verb: str) -> str:
        """The audit action for ``verb``."""
        return f"{self.owner}.{self.entity}.{verb}"


@dataclass(frozen=True, slots=True)
class StoredVersion:
    """One stored version as the store holds it: a body to validate, or None for a tombstone."""

    key: ItemKey
    version: int
    body: Mapping[str, Any] | None
    schema_version: int
    actor: ActorReference
    written_at: datetime
    expires_at: datetime | None

    def expired(self, now: datetime) -> bool:
        """Whether the version's expiry has passed."""
        return self.expires_at is not None and self.expires_at <= now


@dataclass(frozen=True, slots=True)
class ItemVersion[T: BaseModel]:
    """One version read through the kind's model: ``item`` is None for a deletion."""

    key: ItemKey
    version: int
    item: T | None
    actor: ActorReference
    written_at: datetime
    expires_at: datetime | None

    @property
    def deleted(self) -> bool:
        """Whether this version is a tombstone."""
        return self.item is None


@dataclass(frozen=True, slots=True)
class ExportedFile:
    """One exported item: its path under a content root and its YAML text."""

    path: str
    text: str
