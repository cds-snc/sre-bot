"""In-memory RecordStore implementation."""

import threading
from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import Any

from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.records import (
    READ_LIMIT_EXCEEDED,
    AtomicWriteResult,
    AttributePath,
    ConflictReason,
    Expected,
    ExpectedValue,
    IncrementAttribute,
    KeySchema,
    MustNotExist,
    PutRecord,
    RecordChange,
    RecordQuery,
    RecordStore,
    RecordTable,
    RecordWrite,
    RemoveAttribute,
    SetAttribute,
    SortCondition,
    SortOperator,
    SortOrder,
    UpdateRecord,
    WriteConflict,
    resolve_query_key,
    validate_atomic_writes,
    validate_read_limit,
    validate_record_item,
    validate_record_update,
)

type _FullKey = tuple[Any, ...]


def _key_attributes(key: KeySchema) -> tuple[str, ...]:
    return (key.partition,) if key.sort is None else (key.partition, key.sort)


def _matches(value: Any, condition: SortCondition) -> bool:
    match condition.operator:
        case SortOperator.EQ:
            return bool(value == condition.value)
        case SortOperator.LT:
            bound = condition.value
            if isinstance(bound, str):
                return type(value) is str and value < bound
            return type(value) is type(bound) and value < bound
        case SortOperator.BEGINS_WITH:
            return isinstance(value, str) and value.startswith(str(condition.value))


def _guard_holds(item: dict[str, Any], expected: Mapping[str, ExpectedValue]) -> bool:
    return all(
        _guarded(item, attribute) is None if value is None else _guarded(item, attribute) == value
        for attribute, value in expected.items()
    )


def _guarded(item: Mapping[str, Any], attribute: str) -> Any:
    """The value a guard compares: the top-level attribute, or the one nested at an ``AttributePath``.

    ``None`` stands for an absent attribute, a stored null and a path through a value
    that is not a map alike, because the records contract counts a stored null as
    absent (DynamoDB's guard is ``attribute_not_exists OR = null``).
    """
    if not isinstance(attribute, AttributePath):
        return item.get(attribute)
    current: Any = item
    for segment in attribute.segments:
        if not isinstance(current, Mapping):
            return None
        current = current.get(segment)
    return current


def _apply(item: dict[str, Any], change: RecordChange) -> None:
    match change:
        case SetAttribute(attribute, value):
            item[attribute] = deepcopy(value)
        case RemoveAttribute(attribute):
            item.pop(attribute, None)
        case IncrementAttribute(attribute, delta):
            item[attribute] = item.get(attribute, 0) + delta


def _conflict(write: RecordWrite, current: dict[str, Any] | None) -> ConflictReason | None:
    """The reason a write's condition fails against the item it names (``None`` when absent), or ``None``."""
    match write:
        case PutRecord(condition=MustNotExist()):
            return ConflictReason.EXISTS if current is not None else None
        case PutRecord(condition=Expected(values=values)):
            return None if _guard_holds(current or {}, values) else ConflictReason.GUARD
        case PutRecord():
            return None
        case UpdateRecord(expected=expected):
            if current is None:
                return ConflictReason.MISSING
            return ConflictReason.GUARD if expected and not _guard_holds(current, expected) else None


class InMemoryRecordStore(RecordStore):
    """In-memory record store keyed by each table's full key.

    Mirrors the DynamoDB-backed store's semantics (overwrite on put,
    full-key conditional create, key-condition queries with sort order and a
    total limit, atomic guarded updates, a capped whole-table read) while keeping data in process memory
    for deterministic tests and development. One lock serializes every
    operation so concurrent callers see the same atomicity as the real store.
    """

    def __init__(self) -> None:
        self._tables: dict[str, dict[_FullKey, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def _full_key(self, table: RecordTable, item: dict[str, Any]) -> _FullKey | None:
        attributes = _key_attributes(table.key)
        if any(item.get(attribute) is None for attribute in attributes):
            return None
        return tuple(item[attribute] for attribute in attributes)

    @staticmethod
    def _missing_key(table: RecordTable) -> OperationResult:
        return OperationResult.error(
            status=OperationStatus.PERMANENT_ERROR,
            message=f"Missing key attribute for {table.name}: {', '.join(_key_attributes(table.key))}",
        )

    @staticmethod
    def _not_found(table: RecordTable) -> OperationResult:
        return OperationResult.error(status=OperationStatus.NOT_FOUND, message=f"Item not found in {table.name}")

    def put(self, table: RecordTable, item: dict[str, Any]) -> OperationResult:
        validate_record_item(item)
        full_key = self._full_key(table, item)
        if full_key is None:
            return self._missing_key(table)
        with self._lock:
            self._tables.setdefault(table.name, {})[full_key] = deepcopy(item)
        return OperationResult.success(data=None)

    def put_if_not_exists(self, table: RecordTable, item: dict[str, Any]) -> OperationResult:
        validate_record_item(item)
        full_key = self._full_key(table, item)
        if full_key is None:
            return self._missing_key(table)
        with self._lock:
            records = self._tables.setdefault(table.name, {})
            if full_key in records:
                return OperationResult.success(data=False, message="Item already exists")
            records[full_key] = deepcopy(item)
        return OperationResult.success(data=True, message="Item created")

    def get(self, table: RecordTable, key: dict[str, Any]) -> OperationResult:
        full_key = self._full_key(table, key)
        with self._lock:
            item = self._tables.get(table.name, {}).get(full_key) if full_key is not None else None
            if item is None:
                return self._not_found(table)
            return OperationResult.success(data=deepcopy(item))

    def query(self, table: RecordTable, spec: RecordQuery) -> OperationResult:
        key = resolve_query_key(table, spec)
        required = _key_attributes(key)
        with self._lock:
            records = deepcopy(
                [
                    item
                    for item in self._tables.get(table.name, {}).values()
                    if all(attribute in item for attribute in required) and item[key.partition] == spec.partition
                ]
            )
        if spec.sort is not None and key.sort is not None:
            condition, sort_attribute = spec.sort, key.sort
            records = [item for item in records if _matches(item[sort_attribute], condition)]
        if key.sort is not None:
            sort_attribute = key.sort
            records.sort(key=lambda item: item[sort_attribute], reverse=spec.order is SortOrder.DESC)
        if spec.limit is not None:
            records = records[: spec.limit]
        index = table.indexes.get(spec.index) if spec.index is not None else None
        if index is not None and index.keys_only:
            projected = _key_attributes(table.key) + required
            records = [{name: item[name] for name in projected if name in item} for item in records]
        return OperationResult.success(data=records)

    def delete(self, table: RecordTable, key: dict[str, Any]) -> OperationResult:
        full_key = self._full_key(table, key)
        if full_key is None:
            return self._missing_key(table)
        with self._lock:
            self._tables.get(table.name, {}).pop(full_key, None)
        return OperationResult.success(data=None)

    def update(
        self,
        table: RecordTable,
        key: dict[str, Any],
        changes: Sequence[RecordChange],
        *,
        expected: Mapping[str, ExpectedValue] | None = None,
    ) -> OperationResult:
        validate_record_update(table, key, changes, expected)
        full_key = self._full_key(table, key)
        with self._lock:
            current = self._tables.get(table.name, {}).get(full_key) if full_key is not None else None
            if current is None or full_key is None:
                return self._not_found(table)
            if expected and not _guard_holds(current, expected):
                return OperationResult.success(data=None, message="Guard not satisfied")
            updated = deepcopy(current)
            for change in changes:
                _apply(updated, change)
            self._tables[table.name][full_key] = updated
            return OperationResult.success(data=deepcopy(updated))

    def write_atomically(self, writes: Sequence[RecordWrite]) -> OperationResult[AtomicWriteResult]:
        validate_atomic_writes(writes)
        with self._lock:
            targets: list[tuple[dict[_FullKey, dict[str, Any]], _FullKey]] = []
            for index, write in enumerate(writes):
                named = write.item if isinstance(write, PutRecord) else write.key
                full_key = tuple(named[attribute] for attribute in _key_attributes(write.table.key))
                records = self._tables.setdefault(write.table.name, {})
                reason = _conflict(write, records.get(full_key))
                if reason is not None:
                    return OperationResult.success(data=AtomicWriteResult(WriteConflict(index, reason)))
                targets.append((records, full_key))
            for write, (records, full_key) in zip(writes, targets, strict=True):
                if isinstance(write, PutRecord):
                    records[full_key] = deepcopy(dict(write.item))
                    continue
                updated = deepcopy(records[full_key])
                for change in write.changes:
                    _apply(updated, change)
                records[full_key] = updated
        return OperationResult.success(data=AtomicWriteResult())

    def read_all(self, table: RecordTable, *, max_items: int) -> OperationResult:
        validate_read_limit(max_items)
        with self._lock:
            records = list(self._tables.get(table.name, {}).values())
            if len(records) > max_items:
                return OperationResult.error(
                    status=OperationStatus.PERMANENT_ERROR,
                    message=f"{table.name} holds more than {max_items} items",
                    error_code=READ_LIMIT_EXCEEDED,
                )
            return OperationResult.success(data=deepcopy(records))
