"""The version store over the records contract (decisions/managed-content.md, cloud-portability.md contract 4).

A scope is one partition and a version's sort key starts with its item id, so one scope's items and
one item's versions are each a single strongly consistent table query, with no index:

- ``item_key``: ``<owner>/<kind>#<scope>``;
- ``version_key``: ``<item id>#v#`` and the version in six digits (``standup#v#000001``).

A version is created only if its key is absent, so of two writers of the same next version one
stores it. Kind, scope, item id and version are also stored as plain attributes. An async port over
the sync ``RecordStore``: each call runs in one ``asyncio.to_thread`` here, never in callers
(decisions/outbound-clients.md async ports).
"""

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from capabilities.managed_content.domain import VERSION_DIGITS, ItemKey, StoredVersion
from contracts.operations.result import OperationResult
from contracts.records import KeySchema, RecordQuery, RecordStore, RecordTable, SortCondition, SortOperator, SortOrder
from contracts.security import ActorKind, ActorReference

PARTITION = "item_key"
SORT = "version_key"
EXPIRY_ATTRIBUTE = "expires_at"


def managed_content_table(name: str) -> RecordTable:
    """A managed-content table: keyed by scope partition and item version, no index."""
    return RecordTable(name=name, key=KeySchema(partition=PARTITION, sort=SORT))


def _partition(kind_id: str, scope: str) -> str:
    return f"{kind_id}#{scope}"


def _prefix(item_id: str) -> str:
    return f"{item_id}#v#"


def _sort(item_id: str, version: int) -> str:
    return f"{_prefix(item_id)}{version:0{VERSION_DIGITS}d}"


def _integer(value: Any) -> int:
    # The DynamoDB deserializer returns numbers as Decimal.
    return int(value) if isinstance(value, Decimal) else value


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def _encode(kind_id: str, version: StoredVersion) -> dict[str, Any]:
    item: dict[str, Any] = {
        PARTITION: _partition(kind_id, version.key.scope),
        SORT: _sort(version.key.item_id, version.version),
        "kind": kind_id,
        "scope": version.key.scope,
        "item_id": version.key.item_id,
        "version": version.version,
        "schema_version": version.schema_version,
        "deleted": version.body is None,
        "actor_kind": version.actor.kind.value,
        "actor_issuer": version.actor.issuer,
        "actor_subject": version.actor.subject,
        "written_at": version.written_at.astimezone(UTC).isoformat(),
    }
    if version.body is not None:
        item["body"] = dict(version.body)
    if version.expires_at is not None:
        item[EXPIRY_ATTRIBUTE] = int(version.expires_at.timestamp())
    return item


def _decode(item: Mapping[str, Any]) -> StoredVersion:
    expires = item.get(EXPIRY_ATTRIBUTE)
    return StoredVersion(
        key=ItemKey(scope=item["scope"], item_id=item["item_id"]),
        version=_integer(item["version"]),
        body=None if item.get("deleted") else _plain(item.get("body", {})),
        schema_version=_integer(item["schema_version"]),
        actor=ActorReference(kind=ActorKind(item["actor_kind"]), issuer=item["actor_issuer"], subject=item["actor_subject"]),
        written_at=datetime.fromisoformat(item["written_at"]),
        expires_at=None if expires is None else datetime.fromtimestamp(_integer(expires), UTC),
    )


def _versions(result: OperationResult[Any]) -> OperationResult[tuple[StoredVersion, ...]]:
    if not result.is_success:
        return OperationResult.error(result.status, result.message or "the version store refused", result.error_code)
    return OperationResult.success(data=tuple(_decode(item) for item in result.data or ()))


class VersionStore:
    """One managed-content table's versions, read and created through the records contract."""

    def __init__(self, records: RecordStore, table: RecordTable) -> None:
        self._records = records
        self.table = table

    async def create(self, kind_id: str, version: StoredVersion) -> OperationResult[bool]:
        """Create ``version`` if its key is absent: True when stored, False when it already existed."""
        return await asyncio.to_thread(self._records.put_if_not_exists, self.table, _encode(kind_id, version))

    async def newest(self, kind_id: str, key: ItemKey) -> OperationResult[StoredVersion | None]:
        """The item's highest stored version, tombstone or expired included; None when it has none."""
        read = await self._item_query(kind_id, key, order=SortOrder.DESC, limit=1)
        if not read.is_success:
            return OperationResult.error(read.status, read.message or "the version store refused", read.error_code)
        return OperationResult.success(data=(read.data or (None,))[0])

    async def version(self, kind_id: str, key: ItemKey, version: int) -> OperationResult[StoredVersion | None]:
        """One version of the item, or None when it is not stored."""
        spec = RecordQuery(
            partition=_partition(kind_id, key.scope), sort=SortCondition(SortOperator.EQ, _sort(key.item_id, version))
        )
        read = _versions(await asyncio.to_thread(self._records.query, self.table, spec))
        if not read.is_success:
            return OperationResult.error(read.status, read.message or "the version store refused", read.error_code)
        return OperationResult.success(data=(read.data or (None,))[0])

    async def item_versions(
        self, kind_id: str, key: ItemKey, *, order: SortOrder = SortOrder.DESC
    ) -> OperationResult[tuple[StoredVersion, ...]]:
        """Every stored version of one item, newest first unless ``order`` says otherwise."""
        return await self._item_query(kind_id, key, order=order, limit=None)

    async def scope_versions(self, kind_id: str, scope: str) -> OperationResult[tuple[StoredVersion, ...]]:
        """Every stored version of every item of the scope, by item id then version."""
        spec = RecordQuery(partition=_partition(kind_id, scope))
        return _versions(await asyncio.to_thread(self._records.query, self.table, spec))

    async def remove(self, kind_id: str, key: ItemKey, version: int) -> OperationResult[Any]:
        """Delete one version's item."""
        record_key = {PARTITION: _partition(kind_id, key.scope), SORT: _sort(key.item_id, version)}
        return await asyncio.to_thread(self._records.delete, self.table, record_key)

    async def _item_query(
        self, kind_id: str, key: ItemKey, *, order: SortOrder, limit: int | None
    ) -> OperationResult[tuple[StoredVersion, ...]]:
        spec = RecordQuery(
            partition=_partition(kind_id, key.scope),
            sort=SortCondition(SortOperator.BEGINS_WITH, _prefix(key.item_id)),
            order=order,
            limit=limit,
        )
        return _versions(await asyncio.to_thread(self._records.query, self.table, spec))
