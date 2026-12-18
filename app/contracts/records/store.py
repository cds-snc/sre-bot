"""Protocol contract for the record store.

Defines the runtime-checkable interface consumed by feature packages and
infrastructure services, and the vendor-neutral value types it speaks:
a table declares its key layout once (``RecordTable``) and reads describe
what they want (``RecordQuery``), never how a backend expresses it.
Writes to an existing item describe their changes (``RecordChange``) and
an optional equality guard, on a top-level attribute or on one nested in a map
(``AttributePath``), never a backend update expression. Several writes
apply together or not at all (``write_atomically``), each with its own
condition. A whole-table
read (``read_all``) returns every item or an error past the caller's cap.
Concrete implementations can vary by backing store.
"""

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Protocol, Self, runtime_checkable

from contracts.operations.result import OperationResult

type KeyValue = str | int


@dataclass(frozen=True, slots=True)
class KeySchema:
    """Key attribute names: a partition attribute and an optional sort attribute."""

    partition: str
    sort: str | None = None


@dataclass(frozen=True, slots=True)
class RecordIndex:
    """A secondary index: the backend's own index name, its key layout and what it projects.

    ``keys_only`` declares an index that holds only the table's keys and its own (DynamoDB
    ``KEYS_ONLY``), for a lookup whose items carry personal data: its query answers those keys,
    and the caller reads the item by key.
    """

    physical_name: str
    key: KeySchema
    keys_only: bool = False


@dataclass(frozen=True, slots=True)
class RecordTable:
    """A table's name and key layout, declared once by the repository that owns it.

    ``indexes`` maps a logical name (for example ``"by_user"``) to the
    index it stands for, so callers never name a backend index directly.
    """

    name: str
    key: KeySchema
    indexes: Mapping[str, RecordIndex] = field(default_factory=lambda: MappingProxyType({}), hash=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "indexes", MappingProxyType(dict(self.indexes)))


class SortOperator(StrEnum):
    """Sort-key comparisons with a consumer today.

    ``gt`` and ``between`` are deferred until a caller needs them; ``between``
    is what the audit trail's unimplemented ``end_time`` bound would use.
    ``begins_with`` lowers to a key range on stores without a prefix
    operator (Azure Table, Firestore), ``STARTSWITH`` on Cosmos DB and
    ``LIKE 'prefix%'`` on Postgres.
    """

    EQ = "eq"
    LT = "lt"
    BEGINS_WITH = "begins_with"


class SortOrder(StrEnum):
    """Result order on the effective sort key."""

    ASC = "asc"
    DESC = "desc"


@dataclass(frozen=True, slots=True)
class SortCondition:
    """A comparison applied to the sort attribute."""

    operator: SortOperator
    value: KeyValue


@dataclass(frozen=True, slots=True)
class RecordQuery:
    """A key-condition read: partition equality plus an optional sort condition.

    Attributes:
        partition: Value the partition attribute must equal.
        sort: Optional condition on the sort attribute.
        index: Optional logical index name declared on the table.
        limit: Maximum number of items returned in total; ``None`` returns every match.
        order: Order of results on the sort attribute.
    """

    partition: KeyValue
    sort: SortCondition | None = None
    index: str | None = None
    limit: int | None = None
    order: SortOrder = SortOrder.ASC

    def __post_init__(self) -> None:
        if self.sort is not None and self.sort.operator is SortOperator.BEGINS_WITH and not isinstance(self.sort.value, str):
            raise ValueError("begins_with requires a string value")
        if self.limit is not None and self.limit < 1:
            raise ValueError("limit must be at least 1")


def resolve_query_key(table: RecordTable, spec: RecordQuery) -> KeySchema:
    """Return the key layout a query runs against: the table's or its index's.

    Raises:
        ValueError: The index is not declared on the table, or a sort
            condition targets a key layout without a sort attribute. Both are
            caller programming errors, not runtime backend failures.
    """
    if spec.index is None:
        key = table.key
    elif spec.index in table.indexes:
        key = table.indexes[spec.index].key
    else:
        raise ValueError(f"index {spec.index!r} is not declared on table {table.name!r}")
    if spec.sort is not None and key.sort is None:
        raise ValueError(f"sort condition given but the key of {table.name!r} has no sort attribute")
    return key


@dataclass(frozen=True, slots=True)
class SetAttribute:
    """Set a non-key attribute to a value, adding it when absent."""

    attribute: str
    value: Any


@dataclass(frozen=True, slots=True)
class RemoveAttribute:
    """Remove a non-key attribute; removing an absent attribute is a no-op."""

    attribute: str


@dataclass(frozen=True, slots=True)
class IncrementAttribute:
    """Add an integer delta to a numeric attribute; an absent attribute counts as 0."""

    attribute: str
    delta: int


type RecordChange = SetAttribute | RemoveAttribute | IncrementAttribute

type ExpectedValue = KeyValue | bool | None

# Attribute names under this prefix belong to the record stores, never to callers.
RESERVED_ATTRIBUTE_PREFIX = "_rs_"


def _check_attribute_name(attribute: str) -> None:
    if attribute.startswith(RESERVED_ATTRIBUTE_PREFIX):
        raise ValueError(f"attribute {attribute!r} uses the reserved prefix {RESERVED_ATTRIBUTE_PREFIX!r}")


class AttributePath(str):
    """An update guard on an attribute nested in a map attribute, named from the top-level attribute down.

    Its value is the segments joined by dots, so it is a key of an update's
    ``expected`` mapping like a top-level attribute name; a plain string, dotted or
    not, always names one top-level attribute. A path equals and hashes only as a
    path with the same segments, never as the plain string with its text, so one
    mapping holds a dotted top-level guard and the nested one as two guards. A
    store compares the nested value (DynamoDB document path, PostgreSQL jsonb
    path, Cosmos DB conditional patch).

    Raises:
        ValueError: fewer than two segments, an empty or dotted segment, or a first
            segment under ``RESERVED_ATTRIBUTE_PREFIX``.
    """

    __slots__ = ()

    def __new__(cls, *segments: str) -> Self:
        if len(segments) < 2:
            raise ValueError("an attribute path needs at least two segments")
        if any(not segment or "." in segment for segment in segments):
            raise ValueError(f"every attribute path segment is a non-empty name without a dot: {segments!r}")
        _check_attribute_name(segments[0])
        return super().__new__(cls, ".".join(segments))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, AttributePath) and str.__eq__(self, other)

    def __ne__(self, other: object) -> bool:
        return not self == other

    def __hash__(self) -> int:
        return hash((AttributePath, str(self)))

    @property
    def segments(self) -> tuple[str, ...]:
        """The attribute names from the top-level attribute down."""
        return tuple(self.split("."))

    @property
    def top(self) -> str:
        """The top-level attribute the path is in."""
        return self.segments[0]


# Error code of a whole-table read whose table holds more items than the caller's cap.
READ_LIMIT_EXCEEDED = "RECORD_READ_LIMIT_EXCEEDED"


def validate_read_limit(max_items: int) -> None:
    """Check a whole-table read's cap.

    Raises:
        ValueError: ``max_items`` is below 1, a caller programming error.
    """
    if max_items < 1:
        raise ValueError("max_items must be at least 1")


def validate_record_item(item: Mapping[str, Any]) -> None:
    """Check that an item written by a caller names no reserved attribute.

    Raises:
        ValueError: An attribute name starts with ``RESERVED_ATTRIBUTE_PREFIX``,
            a caller programming error.
    """
    for attribute in item:
        _check_attribute_name(attribute)


def validate_record_update(
    table: RecordTable,
    key: Mapping[str, Any],
    changes: Sequence[RecordChange],
    expected: Mapping[str, ExpectedValue] | None,
) -> None:
    """Check an update's inputs against the table's key layout.

    Raises:
        ValueError: The key does not name exactly the table's key attributes,
            a change or guard entry targets a key attribute, the change set is
            empty, one attribute is named by more than one change, or an
            increment delta is not an ``int``, or a change or guard names a
            reserved attribute. All are caller programming errors, not
            runtime backend failures.
    """
    key_attributes = _key_attribute_names(table)
    if set(key) != key_attributes or any(key[attribute] is None for attribute in key_attributes):
        raise ValueError(f"key must name exactly the key attributes of {table.name!r}: {sorted(key_attributes)}")
    if not changes:
        raise ValueError("update requires at least one change")
    seen: set[str] = set()
    for change in changes:
        _check_attribute_name(change.attribute)
        if change.attribute in key_attributes:
            raise ValueError(f"change on key attribute {change.attribute!r}")
        if change.attribute in seen:
            raise ValueError(f"attribute {change.attribute!r} is named by more than one change")
        seen.add(change.attribute)
        if isinstance(change, IncrementAttribute) and type(change.delta) is not int:
            raise ValueError(f"increment delta for {change.attribute!r} must be an integer")
    _check_guard(key_attributes, expected or {})


def _key_attribute_names(table: RecordTable) -> set[str]:
    return {table.key.partition} if table.key.sort is None else {table.key.partition, table.key.sort}


def _check_guard(key_attributes: set[str], expected: Mapping[str, ExpectedValue]) -> None:
    for attribute in expected:
        top = attribute.top if isinstance(attribute, AttributePath) else attribute
        _check_attribute_name(top)
        if top in key_attributes:
            raise ValueError(f"guard on key attribute {top!r}")


@dataclass(frozen=True, slots=True)
class MustNotExist:
    """Put condition: no item with the write's full key exists."""


@dataclass(frozen=True, slots=True)
class Expected:
    """Put condition: an equality guard with the update guard's rules.

    A ``None`` value means the attribute is absent (a stored null counts as
    absent), and an ``AttributePath`` key guards a nested attribute. An item
    that does not exist holds no attribute, so a guard of only ``None`` values
    lets the put create it and any other guard fails on it.

    Raises:
        ValueError: The guard names no attribute.
    """

    values: Mapping[str, ExpectedValue]

    def __post_init__(self) -> None:
        if not self.values:
            raise ValueError("a put guard needs at least one attribute")
        object.__setattr__(self, "values", MappingProxyType(dict(self.values)))


type PutCondition = MustNotExist | Expected


@dataclass(frozen=True, slots=True)
class PutRecord:
    """Write a whole item, with an optional condition; the item is deep-copied at construction."""

    table: RecordTable
    item: Mapping[str, Any]
    condition: PutCondition | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "item", MappingProxyType(deepcopy(dict(self.item))))


@dataclass(frozen=True, slots=True)
class UpdateRecord:
    """Change an existing item, with ``update``'s rules: the item must exist and ``expected`` guards it."""

    table: RecordTable
    key: Mapping[str, Any]
    changes: Sequence[RecordChange]
    expected: Mapping[str, ExpectedValue] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", MappingProxyType(dict(self.key)))
        object.__setattr__(self, "changes", tuple(self.changes))
        if self.expected is not None:
            object.__setattr__(self, "expected", MappingProxyType(dict(self.expected)))


type RecordWrite = PutRecord | UpdateRecord


class ConflictReason(StrEnum):
    """Why a write's condition failed.

    ``EXISTS``: a ``MustNotExist`` put met an item. ``MISSING``: an update
    named no item. ``GUARD``: an equality guard did not hold.
    """

    EXISTS = "exists"
    MISSING = "missing"
    GUARD = "guard"


@dataclass(frozen=True, slots=True)
class WriteConflict:
    """The first write, by its position in the batch, whose condition failed."""

    index: int
    reason: ConflictReason


@dataclass(frozen=True, slots=True)
class AtomicWriteResult:
    """The outcome of an atomic write: every item written, or a conflict and nothing written."""

    conflict: WriteConflict | None = None

    @property
    def committed(self) -> bool:
        """Whether every write in the batch was applied."""
        return self.conflict is None


# Most writes one atomic write may carry: the lowest cap among the stores the
# records contract targets (DynamoDB transactions, Azure Table entity group transactions).
MAX_ATOMIC_WRITES = 100


def validate_atomic_writes(writes: Sequence[RecordWrite]) -> None:
    """Check an atomic write's batch before any I/O.

    Raises:
        ValueError: The batch is empty or holds more than ``MAX_ATOMIC_WRITES``
            writes; one item (table and full key) is written more than once; a
            put's item lacks a key attribute, names a reserved attribute or
            guards a key attribute; an update breaks ``validate_record_update``.
            All are caller programming errors.
    """
    if not writes:
        raise ValueError("an atomic write needs at least one write")
    if len(writes) > MAX_ATOMIC_WRITES:
        raise ValueError(f"an atomic write carries at most {MAX_ATOMIC_WRITES} writes, got {len(writes)}")
    seen: set[tuple[str, tuple[Any, ...]]] = set()
    for write in writes:
        key_attributes = _key_attribute_names(write.table)
        match write:
            case PutRecord(table=table, item=item, condition=condition):
                validate_record_item(item)
                if any(item.get(attribute) is None for attribute in key_attributes):
                    raise ValueError(f"item must name the key attributes of {table.name!r}: {sorted(key_attributes)}")
                if isinstance(condition, Expected):
                    _check_guard(key_attributes, condition.values)
                key: Mapping[str, Any] = item
            case UpdateRecord(table=table, key=key, changes=changes, expected=expected):
                validate_record_update(table, key, changes, expected)
        identity = (write.table.name, tuple(key[attribute] for attribute in sorted(key_attributes)))
        if identity in seen:
            raise ValueError(f"item {identity!r} is written more than once in one atomic write")
        seen.add(identity)


@runtime_checkable
class RecordStore(Protocol):
    """Record operations abstracted over the backing store.

    Index semantics: an index query returns full items, like a table query
    (indexes are declared with every attribute projected), so a caller never
    follows it with a ``get``; an index declared ``keys_only`` returns the
    table's and the index's key attributes only, and its caller reads by key. An item missing any of an index's key
    attributes is excluded from that index's queries (sparse indexes), so
    removing an attribute takes the item out of the index. Index reads may be
    eventually consistent and index keys are not unique.

    Read consistency: ``get`` and a query on the table's own key are strongly
    consistent as of their start, so every write completed before them is
    included and a re-read after a write sees it; only an index query may lag
    (decisions/cloud-portability.md contract 4).

    ``update`` changes one existing item atomically and never creates one:

    - every change in the call applies together, or none does;
    - ``expected`` is an equality guard on non-key attributes, checked in the
      same atomic step; a ``None`` value means the attribute is absent, and a
      stored null counts as absent; a key that is an ``AttributePath`` guards the
      attribute nested at that path (``None``: the map or the field is absent or
      null, and a value that is not a map on the way holds no field);
    - an applied update returns ``success`` with the full updated item, a
      missing item returns ``NOT_FOUND``, and an unmet guard returns
      ``success`` with ``data=None`` and nothing written;
    - an increment is not idempotent: an SDK retry after a lost response may
      apply it twice, which is acceptable for counters;
    - a guarded update retried by the SDK after a lost response finds its own
      write and reports the guard unmet; a caller that must tell its own write
      from another writer's re-reads the item.

    ``put_if_not_exists`` returns ``data=True`` only to the call that created
    the item, including when the SDK retried that call after a lost response,
    and ``data=False`` when the item already existed. A store may keep its own
    bookkeeping on items under ``RESERVED_ATTRIBUTE_PREFIX``; reads never
    return it, and an item, change or guard naming such an attribute raises
    ``ValueError``.

    ``read_all`` reads every item of the table (never an index) for a batch
    job or a configuration-sized table; it is never a lookup, which goes
    through a declared index, nor a user-facing listing, except a managed
    kind's admin listing paged in memory under the kind's item limit
    (decisions/cloud-portability.md contract 4):

    - it returns ``success`` with every item, or ``PERMANENT_ERROR`` with
      ``READ_LIMIT_EXCEEDED`` and no data when the table holds more than
      ``max_items``, never a truncated list;
    - ``max_items`` is the caller's expectation of the table's size, taken
      from its package settings; below 1 raises ``ValueError``;
    - the read is strongly consistent as of its start, so every write
      completed before it is included, and its order is unspecified;
    - items carry no store bookkeeping, and any filtering is the caller's.

    ``write_atomically`` applies several writes (``PutRecord``, ``UpdateRecord``)
    to items of one store, in any of its tables, as one all-or-nothing step
    (decisions/cloud-portability.md rule 4):

    - every condition is checked in the same step: a ``MustNotExist`` put, an
      ``Expected`` put guard, and an update's existence and ``expected`` guard
      with ``update``'s rules;
    - when every condition holds it returns ``success`` with an
      ``AtomicWriteResult`` whose ``conflict`` is ``None``; when one fails it
      returns ``success`` with the first failing write's ``WriteConflict``
      (index in the batch and ``ConflictReason``) and writes nothing;
    - a batch stopped by a concurrent write to one of its items, or by
      throttling, returns ``TRANSIENT_ERROR`` and writes nothing; the caller
      may retry it;
    - a call retried by the store's SDK after a lost response is applied
      once; a caller's own retry is a new write, so a ``MustNotExist`` put it
      already made reports ``EXISTS``, and a caller that must tell its own
      write from another writer's re-reads the items;
    - an invalid batch (``validate_atomic_writes``) raises ``ValueError``
      before any I/O; ``MAX_ATOMIC_WRITES`` bounds its size.

    Appending to a list attribute is deliberately not offered: a growing
    sequence, such as incident timeline entries, is stored as its own records
    in a separate table.
    """

    def put(self, table: RecordTable, item: dict[str, Any]) -> OperationResult: ...

    def put_if_not_exists(self, table: RecordTable, item: dict[str, Any]) -> OperationResult: ...

    def get(self, table: RecordTable, key: dict[str, Any]) -> OperationResult: ...

    def query(self, table: RecordTable, spec: RecordQuery) -> OperationResult: ...

    def delete(self, table: RecordTable, key: dict[str, Any]) -> OperationResult: ...

    def update(
        self,
        table: RecordTable,
        key: dict[str, Any],
        changes: Sequence[RecordChange],
        *,
        expected: Mapping[str, ExpectedValue] | None = None,
    ) -> OperationResult: ...

    def read_all(self, table: RecordTable, *, max_items: int) -> OperationResult: ...

    def write_atomically(self, writes: Sequence[RecordWrite]) -> OperationResult[AtomicWriteResult]: ...
