"""Behavior tests for the version store: keys, the conditional create of a version, and its reads.

The store runs over the in-memory record store, which mirrors the DynamoDB store's conditional
create and key-condition queries, so the stored attributes are read back from the table itself.
A scope is one partition and a version key starts with its item id, so one item's versions and one
scope's items are each a single query.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from capabilities.managed_content.api import ItemKey, StoredVersion
from capabilities.managed_content.store import VersionStore, managed_content_table
from contracts.records import RecordQuery
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.unit.capabilities.managed_content.kinds import ADMIN, NOW

pytestmark = pytest.mark.unit

TABLE = managed_content_table("sre_bot_managed_content")
KIND = "example/notes"


def _version(item_id: str, n: int, *, scope: str = "team-a", body: dict[str, object] | None = None) -> StoredVersion:
    return StoredVersion(
        key=ItemKey(scope=scope, item_id=item_id),
        version=n,
        body={"title": f"t{n}", "author": "UADMIN"} if body is None else body,
        schema_version=1,
        actor=ADMIN,
        written_at=NOW,
        expires_at=None,
    )


async def test_a_version_is_stored_under_the_scope_partition_and_the_item_version_key() -> None:
    """The partition is <owner>/<kind>#<scope> and the sort key <item id>#v# and six digits."""
    records = InMemoryRecordStore()
    store = VersionStore(records, TABLE)

    created = await store.create(KIND, _version("standup", 1))

    assert created.is_success and created.data is True
    items = records.query(TABLE, RecordQuery(partition="example/notes#team-a")).data or []
    assert [item["version_key"] for item in items] == ["standup#v#000001"]
    assert items[0]["item_id"] == "standup" and items[0]["scope"] == "team-a" and items[0]["version"] == 1


async def test_creating_an_existing_version_stores_nothing_and_reports_it() -> None:
    """Of two creates of the same version, the second reports False and leaves the first."""
    store = VersionStore(InMemoryRecordStore(), TABLE)
    await store.create(KIND, _version("standup", 1, body={"title": "first", "author": "UADMIN"}))

    second = await store.create(KIND, _version("standup", 1, body={"title": "second", "author": "UADMIN"}))

    assert second.is_success and second.data is False
    newest = await store.newest(KIND, ItemKey(scope="team-a", item_id="standup"))
    assert newest.data is not None and newest.data.body == {"title": "first", "author": "UADMIN"}


async def test_newest_reads_the_highest_version_of_one_item_only() -> None:
    """An item whose id prefixes another's never reads the other's versions."""
    store = VersionStore(InMemoryRecordStore(), TABLE)
    for n in (1, 2, 3):
        await store.create(KIND, _version("stand", n))
    await store.create(KIND, _version("standup", 9))

    newest = await store.newest(KIND, ItemKey(scope="team-a", item_id="stand"))

    assert newest.data is not None and newest.data.version == 3


async def test_item_versions_read_newest_first_and_scope_versions_by_item_and_version() -> None:
    """History is newest first; a scope reads every version of every item, oldest first per item."""
    store = VersionStore(InMemoryRecordStore(), TABLE)
    for item_id, n in (("b", 1), ("a", 1), ("a", 2), ("b", 2)):
        await store.create(KIND, _version(item_id, n))
    await store.create(KIND, _version("a", 1, scope="team-b"))

    history = await store.item_versions(KIND, ItemKey(scope="team-a", item_id="a"))
    scope = await store.scope_versions(KIND, "team-a")

    assert [v.version for v in history.data or ()] == [2, 1]
    assert [(v.key.item_id, v.version) for v in scope.data or ()] == [("a", 1), ("a", 2), ("b", 1), ("b", 2)]


async def test_a_tombstone_and_an_expiry_round_trip() -> None:
    """A deletion stores no body; an expiry is stored as epoch seconds in expires_at and read back."""
    records = InMemoryRecordStore()
    store = VersionStore(records, managed_content_table("sre_bot_managed_content_expiring"))
    expires = datetime(2026, 12, 20, tzinfo=UTC)
    tombstone = StoredVersion(
        key=ItemKey(scope="team-a", item_id="x"),
        version=2,
        body=None,
        schema_version=1,
        actor=ADMIN,
        written_at=NOW,
        expires_at=expires,
    )

    await store.create(KIND, tombstone)
    read = await store.version(KIND, tombstone.key, 2)

    assert read.data == tombstone
    stored = (records.query(store.table, RecordQuery(partition="example/notes#team-a")).data or [])[0]
    assert stored["expires_at"] == int(expires.timestamp()) and stored["deleted"] is True


async def test_numbers_read_back_as_decimals_decode_to_integers() -> None:
    """The DynamoDB deserializer returns Decimal for numbers; the store reads them as integers."""
    records = InMemoryRecordStore()
    store = VersionStore(records, TABLE)
    await store.create(KIND, _version("a", 1))
    item = (records.query(TABLE, RecordQuery(partition="example/notes#team-a")).data or [])[0]
    records.put(TABLE, item | {"version": Decimal(1), "schema_version": Decimal(1)})

    read = await store.newest(KIND, ItemKey(scope="team-a", item_id="a"))

    assert read.data is not None and read.data.version == 1 and type(read.data.version) is int


async def test_removing_a_version_deletes_that_version_only() -> None:
    """Pruning removes one version's item and keeps the others."""
    store = VersionStore(InMemoryRecordStore(), TABLE)
    for n in (1, 2):
        await store.create(KIND, _version("a", n))

    removed = await store.remove(KIND, ItemKey(scope="team-a", item_id="a"), 1)

    assert removed.is_success
    history = await store.item_versions(KIND, ItemKey(scope="team-a", item_id="a"))
    assert [v.version for v in history.data or ()] == [2]
