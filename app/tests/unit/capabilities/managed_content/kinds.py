"""Two example managed kinds and a writer builder for the managed-content tests.

``NOTES`` keeps a version count: titles are unique across a scope (its set check) and a note's
author may change it without the permission (its object check). ``LEAVE`` expires each item the
day after its last day. Neither belongs to a feature; they exercise the generic write path only.
"""

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.managed_content.api import (
    ExpiresAt,
    ItemKey,
    KeepVersions,
    ManagedKind,
    ManagedWriter,
    ObjectAccess,
)
from capabilities.managed_content.settings import ManagedContentSettings
from capabilities.managed_content.store import VersionStore, managed_content_table
from contracts.security import ActorKind, ActorReference, Authorizer
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.fixtures.static_authorizer import StaticAuthorizer

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
ADMIN = ActorReference(kind=ActorKind.USER, issuer="slack:T1", subject="UADMIN")
AUTHOR = ActorReference(kind=ActorKind.USER, issuer="slack:T1", subject="UAUTHOR")
STRANGER = ActorReference(kind=ActorKind.USER, issuer="slack:T1", subject="USTRANGER")
NOTES_PERMISSION = "example.notes.manage"
LEAVE_PERMISSION = "example.leave.manage"


class Note(BaseModel):
    """A short titled note with its author's subject."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1, max_length=40)
    author: str = Field(min_length=1)


class Leave(BaseModel):
    """A person's leave up to an inclusive last day."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    member: str = Field(min_length=1)
    last_day: date


async def unique_titles(items: Mapping[str, Note], changed: str) -> str | None:
    """Refuse a title another note of the scope already uses."""
    title = items[changed].title if changed in items else None
    if title is not None and any(note.title == title for item_id, note in items.items() if item_id != changed):
        return "another note of this scope has the same title"
    return None


async def author_only(actor: ActorReference, key: ItemKey, current: Note | None, proposed: Note | None) -> ObjectAccess:
    """Let a note's author change it; hide notes of the scope named ``private`` from everyone else."""
    if key.scope == "private":
        return ObjectAccess.HIDDEN
    notes = [note for note in (current, proposed) if note is not None]
    return ObjectAccess.ALLOWED if notes and all(note.author == actor.subject for note in notes) else ObjectAccess.DENIED


def leave_expiry(item: Leave) -> datetime:
    """The start of the day after the last day, in UTC."""
    return datetime.combine(item.last_day + timedelta(days=1), time(), tzinfo=UTC)


NOTES: ManagedKind[Note] = ManagedKind(
    owner="example",
    name="notes",
    entity="note",
    model=Note,
    schema_version=1,
    permission=NOTES_PERMISSION,
    retention=KeepVersions(3),
    set_check=unique_titles,
    object_check=author_only,
)

LEAVE: ManagedKind[Leave] = ManagedKind(
    owner="example",
    name="leave",
    entity="leave",
    model=Leave,
    schema_version=1,
    permission=LEAVE_PERMISSION,
    retention=ExpiresAt(leave_expiry),
)


class Clock:
    """A settable clock."""

    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def settings(**values: Any) -> ManagedContentSettings:
    """A [managed_content] slice from values, over the defaults."""
    defaults = {
        "versioned_table_name": "sre_bot_managed_content",
        "expiring_table_name": "sre_bot_managed_content_expiring",
        "write_attempts": 3,
    }
    return ManagedContentSettings.model_validate(defaults | values)


def writer[T: BaseModel](
    kind: ManagedKind[T],
    *,
    records: InMemoryRecordStore | None = None,
    audit: InMemoryAuditTrail | None = None,
    grants: tuple[tuple[ActorReference, str], ...] = ((ADMIN, NOTES_PERMISSION), (ADMIN, LEAVE_PERMISSION)),
    clock: Clock | None = None,
    write_attempts: int = 3,
    authorizer: Authorizer | None = None,
) -> ManagedWriter[T]:
    """A writer for ``kind`` over an in-memory store and trail, and a static authorizer unless one is given."""
    table = managed_content_table("sre_bot_managed_content_expiring" if kind.expiring else "sre_bot_managed_content")
    return ManagedWriter(
        kind,
        versions=VersionStore(records or InMemoryRecordStore(), table),
        audit=audit or InMemoryAuditTrail(),
        authorizer=authorizer or StaticAuthorizer(grants),
        settings=settings(write_attempts=write_attempts),
        clock=clock or Clock(),
    )
