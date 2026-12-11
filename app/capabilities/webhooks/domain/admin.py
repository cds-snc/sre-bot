"""The control plane's read model and the rules its writes follow (pure).

``InstanceRecord`` is what an admin reads of any stored instance that has an ``instance_ref``, legacy
ones without a protocol included (decisions/webhooks.md 5b). Its reader is tolerant of structure, not
of the values a reader acts on: a malformed optional attribute is dropped, while a state, auth tier,
protocol or revision it cannot read is named in ``unreadable`` and never defaulted, and every write to
such a record is refused. A record never holds the URL token or the last write id.

An update is a field mask (AIP-134): only the masked fields change, and the result must still be a
valid instance. A write's If-Match becomes a ``RevisionMatch``: an instance's ETag value is its revision
in canonical decimal, so a tag the API never issued names no revision and matches none. A page token is opaque: URL-safe base64 of a versioned document naming the last
instance listed. A delivery's id is the URL-safe base64 of its delivery id, so the inbox key is always
rebuilt from the instance in the path and an item of another instance cannot be addressed.
"""

import base64
import binascii
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Self

from capabilities.webhooks.domain.inbox import DeliveryOutcome, InboxItem, ItemKind, ItemState
from capabilities.webhooks.domain.kinds import (
    AWS_SNS_PROTOCOL,
    PROTOCOLS,
    UNSIGNED_PROTOCOLS,
    AuthTier,
    Destination,
    InstanceState,
    Owner,
    SenderKind,
)
from contracts.workplace import WorkplaceSystem

_TOKEN_VERSION = 1

# Audit actions on an instance, in the permission id grammar (decisions/authorization.md).
CREATE_ACTION = "webhooks.instance.create"
ENABLE_ACTION = "webhooks.instance.enable"
DISABLE_ACTION = "webhooks.instance.disable"


class InstanceField(StrEnum):
    """The admin-visible fields a write sets; ``state`` only through disable and enable."""

    OWNER = "owner"
    NAME = "name"
    PROTOCOL = "protocol"
    SENDER_KINDS = "sender_kinds"
    TOPIC_ARNS = "topic_arns"
    STATE = "state"


PATCHABLE = frozenset(InstanceField) - {InstanceField.STATE}


@dataclass(frozen=True)
class InstanceRecord:
    """One instance as the admin reads it; ``revision`` counts the changes to what it holds."""

    instance_ref: str
    revision: int
    name: str | None = None
    owner: Owner | None = None
    auth_tier: AuthTier | None = None
    protocol: str | None = None
    sender_kinds: tuple[str, ...] = ()
    destinations: tuple[Destination, ...] = ()
    state: InstanceState | None = None
    topic_arns: tuple[str, ...] = ()
    unreadable: frozenset[str] = field(default=frozenset())


@dataclass(frozen=True)
class InstancePage:
    """One page of the listing, and the token of the next one when more remain."""

    records: tuple[InstanceRecord, ...]
    next_page_token: str | None


@dataclass(frozen=True)
class InstanceObservations:
    """What the legacy route saw on an instance: each fact's first-seen time, and the verified SNS topics.

    Read apart from the record and outside its revision: observations are written by the route, not the admin.
    """

    facts: Mapping[str, str]
    topic_arns: tuple[str, ...]


@dataclass(frozen=True)
class InstancePatch:
    """An update: the masked fields and their new values; a field outside the mask is ignored."""

    fields: frozenset[InstanceField]
    owner: Owner | None = None
    name: str | None = None
    protocol: str | None = None
    sender_kinds: tuple[str, ...] = ()
    topic_arns: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.fields:
            raise ValueError("an update names at least one field")
        if not self.fields <= PATCHABLE:
            raise ValueError("state changes only through disable and enable")


@dataclass(frozen=True, kw_only=True)
class PatchRules:
    """What an update is checked against: the registered kinds, the configured workplaces and the bounds."""

    kinds: Mapping[str, SenderKind]
    tenants: Mapping[WorkplaceSystem, str]
    max_kinds: int
    max_text_chars: int


def patched(record: InstanceRecord, patch: InstancePatch) -> InstanceRecord:
    """The record with the masked fields of ``patch`` written over it."""
    return replace(record, **{name.value: getattr(patch, name.value) for name in patch.fields})


def patch_problem(record: InstanceRecord, patch: InstancePatch, rules: PatchRules) -> str | None:
    """Why ``patch`` cannot be applied to ``record``, or None when the result is a valid instance."""
    result = patched(record, patch)
    masked = patch.fields
    if InstanceField.NAME in masked and (not result.name or not result.name.strip() or len(result.name) > rules.max_text_chars):
        return f"name must be between 1 and {rules.max_text_chars} characters"
    if result.owner is None:
        return "an unclaimed instance is updated only with an owner"
    if InstanceField.OWNER in masked:
        if len(result.owner.team) > rules.max_text_chars:
            return f"the owner's team is at most {rules.max_text_chars} characters"
        contact = result.owner.contact
        if rules.tenants.get(contact.system) != contact.tenant:
            return "the owner's conversation is not in a configured workplace"
    if InstanceField.PROTOCOL in masked and result.protocol not in PROTOCOLS:
        return "the protocol is not one the bot serves"
    if InstanceField.SENDER_KINDS in masked:
        if len(result.sender_kinds) > rules.max_kinds or len(set(result.sender_kinds)) != len(result.sender_kinds):
            return f"sender_kinds lists at most {rules.max_kinds} distinct kinds"
        if any(kind_id not in rules.kinds for kind_id in result.sender_kinds):
            return "sender_kinds names a kind that is not registered"
    handlers = any(rules.kinds[kind_id].handler for kind_id in result.sender_kinds if kind_id in rules.kinds)
    if masked & {InstanceField.SENDER_KINDS, InstanceField.PROTOCOL} and result.protocol in UNSIGNED_PROTOCOLS and handlers:
        return "a kind with a handler never runs on an unsigned protocol"
    if masked & {InstanceField.TOPIC_ARNS, InstanceField.PROTOCOL} and result.topic_arns and result.protocol != AWS_SNS_PROTOCOL:
        return "topic_arns apply to aws_sns instances only"
    return None


# A revision the API issues fits a signed 64-bit integer, so at most 19 digits; a longer tag is never
# issued and is discarded before conversion.
_CANONICAL_DECIMAL = re.compile(r"0|[1-9][0-9]{0,18}")


@dataclass(frozen=True)
class RevisionMatch:
    """The revisions a write's If-Match names, or any revision for ``*``.

    A write that names revisions is conditional: one that differs from the stored revision is refused,
    and a lost guard is never re-planned. An empty set names revisions too, none that exist, so it
    matches nothing.
    """

    revisions: frozenset[int] = field(default=frozenset())
    any_revision: bool = False

    @classmethod
    def from_tags(cls, tags: frozenset[str], *, any_revision: bool = False) -> Self:
        """The match for the strong tag values of an If-Match; a tag the API never issued names no revision."""
        return cls(
            revisions=frozenset(int(tag) for tag in tags if _CANONICAL_DECIMAL.fullmatch(tag)),
            any_revision=any_revision,
        )

    @property
    def names_revision(self) -> bool:
        """Whether the write is conditional on a revision the caller read."""
        return not self.any_revision

    def matches(self, revision: int) -> bool:
        """Whether ``revision``, the stored one, satisfies the match."""
        return self.any_revision or revision in self.revisions


def revision_tag(revision: int) -> str:
    """The opaque value of an instance's ETag: its revision in canonical decimal."""
    return str(revision)


def _encode(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()


def _decode(token: str) -> str | None:
    try:
        return base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
    except binascii.Error, UnicodeDecodeError, ValueError:
        return None


def encode_page_token(after_ref: str) -> str:
    """The opaque token of the page after ``after_ref``."""
    return _encode(json.dumps({"v": _TOKEN_VERSION, "after": after_ref}))


def decode_page_token(token: str) -> str | None:
    """The instance ref a token pages after, or None when the token is not one this version issued."""
    text = _decode(token)
    try:
        document = json.loads(text) if text is not None else None
    except ValueError:
        return None
    if not isinstance(document, dict) or document.get("v") != _TOKEN_VERSION:
        return None
    after = document.get("after")
    return after if isinstance(after, str) else None


@dataclass(frozen=True)
class DeliveryView:
    """One inbox item as the admin lists it: never its envelope, owner token or fingerprint."""

    id: str
    received_at: datetime
    kind: ItemKind
    state: ItemState
    outcome: DeliveryOutcome | None
    attempts: int


def delivery_view(item: InboxItem) -> DeliveryView:
    """The listed view of ``item``."""
    return DeliveryView(
        id=_encode(item.delivery_id),
        received_at=item.received_at,
        kind=item.kind,
        state=item.state,
        outcome=item.last_error,
        attempts=item.attempts,
    )


def delivery_id_of(view_id: str) -> str | None:
    """The delivery id a listed id stands for, or None when it does not decode."""
    decoded = _decode(view_id)
    return decoded if decoded else None
