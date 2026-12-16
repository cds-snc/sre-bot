"""Behavior tests for deleting and restoring a managed item.

A deletion is a tombstone version, so it is restorable; a restore appends a copy of an old version
through the same checks as a write, under today's model and the scope as it is now. An expired
item cannot be restored. Each test writes through the writer and reads back what was appended
and audited.
"""

from datetime import timedelta

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, AuditOutcome, AuditSurface
from capabilities.managed_content.api import ItemKey
from contracts.operations import ErrorCode, OperationStatus
from tests.unit.capabilities.managed_content.kinds import ADMIN, AUTHOR, LEAVE, NOTES, STRANGER, Clock, writer

pytestmark = pytest.mark.unit

AS_ADMIN = AuditCaller(actor=ADMIN, surface=AuditSurface.CHAT)
KEY = ItemKey(scope="team-a", item_id="standup")


async def test_a_deletion_is_a_tombstone_version_and_is_audited() -> None:
    """Delete appends version n+1 with no body and records example.note.delete."""
    audit = InMemoryAuditTrail()
    managed = writer(NOTES, audit=audit)
    await managed.write(AS_ADMIN, KEY, {"title": "one", "author": "U1"})

    result = await managed.delete(AS_ADMIN, KEY, reason="retired")

    assert result.data is not None and result.data.version == 2 and result.data.deleted
    assert (audit.events[-1].action, audit.events[-1].target.revision) == ("example.note.delete", 2)


async def test_deleting_an_absent_item_is_not_found() -> None:
    """Nothing to delete: NOT_FOUND, nothing stored."""
    result = await writer(NOTES).delete(AS_ADMIN, KEY)

    assert result.status is OperationStatus.NOT_FOUND and result.error_code == ErrorCode.NOT_FOUND


async def test_a_deletion_is_restorable() -> None:
    """Restoring version 1 after a delete appends version 3 with version 1's body."""
    audit = InMemoryAuditTrail()
    managed = writer(NOTES, audit=audit)
    await managed.write(AS_ADMIN, KEY, {"title": "one", "author": "U1"})
    await managed.delete(AS_ADMIN, KEY)

    result = await managed.restore(AS_ADMIN, KEY, 1)

    assert result.data is not None and result.data.version == 3 and result.data.item is not None
    assert result.data.item.title == "one"
    assert (audit.events[-1].action, audit.events[-1].outcome) == ("example.note.restore", AuditOutcome.APPLIED)


async def test_restoring_runs_the_set_check_on_the_scope_as_it_is_now() -> None:
    """A restore that would duplicate a title written since is refused like a write."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, KEY, {"title": "Retro", "author": "U1"})
    await managed.write(AS_ADMIN, KEY, {"title": "Standup", "author": "U1"})
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="other"), {"title": "Retro", "author": "U1"})

    result = await managed.restore(AS_ADMIN, KEY, 1)

    assert result.error_code == ErrorCode.INVALID_STATE


async def test_restoring_a_tombstone_or_a_missing_version_is_not_found() -> None:
    """Only a version holding an item can be restored."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, KEY, {"title": "one", "author": "U1"})
    await managed.delete(AS_ADMIN, KEY)

    assert (await managed.restore(AS_ADMIN, KEY, 2)).error_code == ErrorCode.NOT_FOUND
    assert (await managed.restore(AS_ADMIN, KEY, 9)).error_code == ErrorCode.NOT_FOUND


async def test_restore_without_the_permission_goes_through_the_object_check() -> None:
    """A note's author may restore it; someone else is refused and audited."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, KEY, {"title": "one", "author": "UAUTHOR"})
    await managed.write(AS_ADMIN, KEY, {"title": "two", "author": "UAUTHOR"})

    by_author = await managed.restore(AuditCaller(actor=AUTHOR, surface=AuditSurface.CHAT), KEY, 1)
    by_stranger = await managed.restore(AuditCaller(actor=STRANGER, surface=AuditSurface.CHAT), KEY, 1)

    assert by_author.is_success
    assert by_stranger.error_code == ErrorCode.PERMISSION_DENIED


async def test_an_item_cannot_be_written_or_restored_once_its_expiry_has_passed() -> None:
    """An expiry already past refuses the write; an expired version reads as absent, so it is not found."""
    clock = Clock()
    managed = writer(LEAVE, clock=clock)
    leave_key = ItemKey(scope="team-a", item_id="u1-1")
    await managed.write(AS_ADMIN, leave_key, {"member": "U1", "last_day": "2026-12-18"})
    await managed.write(AS_ADMIN, leave_key, {"member": "U1", "last_day": "2026-12-28"})

    past = await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="u1-2"), {"member": "U1", "last_day": "2026-12-01"})
    clock.now += timedelta(days=4)
    restored = await managed.restore(AS_ADMIN, leave_key, 1)

    assert past.error_code == ErrorCode.INVALID_STATE
    assert restored.status is OperationStatus.NOT_FOUND and restored.error_code == ErrorCode.NOT_FOUND


async def test_a_tombstone_of_an_expiring_kind_keeps_the_items_expiry() -> None:
    """The deletion version carries the deleted item's expiry, so the purge takes it with the rest."""
    managed = writer(LEAVE)
    leave_key = ItemKey(scope="team-a", item_id="u1-1")
    written = await managed.write(AS_ADMIN, leave_key, {"member": "U1", "last_day": "2026-12-18"})

    deleted = await managed.delete(AS_ADMIN, leave_key)

    assert written.data is not None and deleted.data is not None
    assert deleted.data.expires_at == written.data.expires_at


async def test_restore_reads_nothing_for_a_caller_the_permission_refuses() -> None:
    """Without the permission and with no object check, an existing and a missing version answer alike, unaudited."""
    audit = InMemoryAuditTrail()
    managed = writer(LEAVE, audit=audit)
    leave_key = ItemKey(scope="team-a", item_id="u1-1")
    await managed.write(AS_ADMIN, leave_key, {"member": "U1", "last_day": "2026-12-28"})
    as_stranger = AuditCaller(actor=STRANGER, surface=AuditSurface.CHAT)

    existing = await managed.restore(as_stranger, leave_key, 1)
    missing = await managed.restore(as_stranger, leave_key, 9)

    assert (existing.status, existing.error_code) == (missing.status, missing.error_code)
    assert existing.error_code == ErrorCode.PERMISSION_DENIED
    assert len(audit.events) == 1


async def test_restoring_a_missing_version_without_the_permission_is_denied_not_absent() -> None:
    """Through the object check, a missing source answers like a refusal, so versions cannot be probed."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, KEY, {"title": "one", "author": "UAUTHOR"})

    result = await managed.restore(AuditCaller(actor=AUTHOR, surface=AuditSurface.CHAT), KEY, 9)

    assert result.error_code == ErrorCode.PERMISSION_DENIED
