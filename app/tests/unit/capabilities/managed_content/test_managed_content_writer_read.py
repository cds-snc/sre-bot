"""Behavior tests for reading managed items: latest, history and a scope's live items.

Readers treat stored content as untrusted: a version the running model cannot read is skipped and
reported with a WARNING, never served. A tombstone reads as absent and an expired item is skipped
before the store's purge removes it. Items are written through the writer and read back from the
same in-memory store; the clock is moved past an expiry rather than waiting for one.
"""

from datetime import timedelta

import pytest
from structlog.testing import capture_logs

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.managed_content.api import ItemKey
from capabilities.managed_content.store import managed_content_table
from contracts.records import RecordQuery
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.unit.capabilities.managed_content.kinds import ADMIN, LEAVE, NOTES, Clock, writer

pytestmark = pytest.mark.unit

AS_ADMIN = AuditCaller(actor=ADMIN, surface=AuditSurface.CHAT)
TABLE = managed_content_table("sre_bot_managed_content")


def _key(item_id: str, scope: str = "team-a") -> ItemKey:
    return ItemKey(scope=scope, item_id=item_id)


async def test_latest_reads_the_newest_version_and_none_for_an_unknown_item() -> None:
    """The latest version is the newest stored; an item never written is absent."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, _key("a"), {"title": "one", "author": "U1"})
    await managed.write(AS_ADMIN, _key("a"), {"title": "two", "author": "U1"})

    latest = await managed.latest(_key("a"))
    unknown = await managed.latest(_key("b"))

    assert latest.data is not None and latest.data.version == 2 and latest.data.item is not None
    assert latest.data.item.title == "two" and latest.data.actor == ADMIN
    assert unknown.is_success and unknown.data is None


async def test_a_tombstone_reads_as_absent_but_stays_in_history() -> None:
    """After a deletion latest is None, history shows the tombstone first, and the scope omits the item."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, _key("a"), {"title": "one", "author": "U1"})
    await managed.delete(AS_ADMIN, _key("a"))

    latest = await managed.latest(_key("a"))
    history = await managed.history(_key("a"))
    scope = await managed.list_scope("team-a")

    assert latest.data is None
    assert [(v.version, v.deleted) for v in history.data or ()] == [(2, True), (1, False)]
    assert scope.data == ()


async def test_list_scope_reads_the_live_latest_of_each_item_in_id_order() -> None:
    """One query per scope: each item's newest live version, sorted by item id, other scopes left out."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, _key("b"), {"title": "b1", "author": "U1"})
    await managed.write(AS_ADMIN, _key("a"), {"title": "a1", "author": "U1"})
    await managed.write(AS_ADMIN, _key("b"), {"title": "b2", "author": "U1"})
    await managed.write(AS_ADMIN, _key("c", scope="team-b"), {"title": "c1", "author": "U1"})

    scope = await managed.list_scope("team-a")

    assert [(v.key.item_id, v.version) for v in scope.data or ()] == [("a", 1), ("b", 2)]


async def test_an_expired_item_is_skipped_before_its_purge() -> None:
    """Once its expiry passes, an item reads as absent everywhere, though the store still holds it."""
    clock, records = Clock(), InMemoryRecordStore()
    managed = writer(LEAVE, records=records, clock=clock)
    await managed.write(AS_ADMIN, _key("u1-1"), {"member": "U1", "last_day": "2026-12-18"})

    clock.now += timedelta(days=3)

    assert (await managed.latest(_key("u1-1"))).data is None
    assert (await managed.history(_key("u1-1"))).data == ()
    assert (await managed.list_scope("team-a")).data == ()
    expiring = managed_content_table("sre_bot_managed_content_expiring")
    assert len(records.read_all(expiring, max_items=10).data or []) == 1


async def test_a_version_the_model_cannot_read_is_skipped_and_reported() -> None:
    """An invalid stored body is never served: the scope skips it and a WARNING names the item."""
    records = InMemoryRecordStore()
    managed = writer(NOTES, records=records)
    await managed.write(AS_ADMIN, _key("a"), {"title": "good", "author": "U1"})
    await managed.write(AS_ADMIN, _key("b"), {"title": "fine", "author": "U1"})
    stored = next(
        i for i in (records.query(TABLE, RecordQuery(partition="example/notes#team-a")).data or []) if i["item_id"] == "b"
    )
    records.put(TABLE, stored | {"body": {"title": 7}})

    with capture_logs() as logs:
        scope = await managed.list_scope("team-a")

    assert [v.key.item_id for v in scope.data or ()] == ["a"]
    [warning] = [log for log in logs if log["log_level"] == "warning"]
    assert warning["event"] == "managed_content_item_invalid"
    assert (warning["kind"], warning["scope"], warning["item_id"], warning["version"]) == ("example/notes", "team-a", "b", 1)
    assert "7" not in str(warning.get("error_types"))
