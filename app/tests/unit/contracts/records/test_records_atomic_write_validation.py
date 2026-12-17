"""Unit tests for the records contract's atomic write inputs.

``validate_atomic_writes`` is called with plain value objects; every rule
that a store would otherwise reject at run time (empty batch, more items than
the contract allows, one item named twice, reserved or key attributes, an
update that breaks the update rules) raises ``ValueError`` before any I/O.
The value types are checked for immutability and for the outcome's
``committed`` flag.
"""

import dataclasses
from typing import Any

import pytest

from contracts.records import (
    MAX_ATOMIC_WRITES,
    AtomicWriteResult,
    ConflictReason,
    Expected,
    KeySchema,
    MustNotExist,
    PutRecord,
    RecordTable,
    SetAttribute,
    UpdateRecord,
    WriteConflict,
    validate_atomic_writes,
)

pytestmark = pytest.mark.unit

TABLE = RecordTable(name="things", key=KeySchema(partition="pk", sort="sk"))
OTHER = RecordTable(name="claims", key=KeySchema(partition="pk"))


def _put(pk: str = "a", **attributes: Any) -> PutRecord:
    return PutRecord(TABLE, {"pk": pk, "sk": "1", **attributes})


def test_valid_batch_across_tables_passes() -> None:
    validate_atomic_writes(
        [
            PutRecord(OTHER, {"pk": "claim#1", "owner": "p1"}, MustNotExist()),
            UpdateRecord(TABLE, {"pk": "a", "sk": "1"}, [SetAttribute("status", "linked")], expected={"status": "new"}),
            _put("b", value=1),
        ]
    )


def test_empty_batch_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one"):
        validate_atomic_writes([])


def test_batch_above_the_contract_cap_is_rejected() -> None:
    writes = [_put(str(index)) for index in range(MAX_ATOMIC_WRITES + 1)]

    with pytest.raises(ValueError, match=str(MAX_ATOMIC_WRITES)):
        validate_atomic_writes(writes)


def test_batch_at_the_contract_cap_passes() -> None:
    validate_atomic_writes([_put(str(index)) for index in range(MAX_ATOMIC_WRITES)])


def test_one_item_named_twice_is_rejected() -> None:
    writes = [_put("a"), UpdateRecord(TABLE, {"pk": "a", "sk": "1"}, [SetAttribute("x", 1)])]

    with pytest.raises(ValueError, match="more than once"):
        validate_atomic_writes(writes)


def test_same_key_in_two_tables_is_two_items() -> None:
    validate_atomic_writes([PutRecord(OTHER, {"pk": "a"}), PutRecord(RecordTable("third", OTHER.key), {"pk": "a"})])


def test_put_missing_a_key_attribute_is_rejected() -> None:
    with pytest.raises(ValueError, match="key attributes"):
        validate_atomic_writes([PutRecord(TABLE, {"pk": "a"})])


def test_put_naming_a_reserved_attribute_is_rejected() -> None:
    with pytest.raises(ValueError, match="reserved"):
        validate_atomic_writes([_put(_rs_token="x")])


def test_put_guard_on_a_key_attribute_is_rejected() -> None:
    with pytest.raises(ValueError, match="key attribute"):
        validate_atomic_writes([PutRecord(TABLE, {"pk": "a", "sk": "1"}, Expected({"pk": "a"}))])


def test_update_breaking_the_update_rules_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one change"):
        validate_atomic_writes([UpdateRecord(TABLE, {"pk": "a", "sk": "1"}, [])])


def test_empty_put_guard_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one attribute"):
        Expected({})


def test_value_types_are_immutable() -> None:
    guard = Expected({"status": "new"})
    write = PutRecord(OTHER, {"pk": "a"}, guard)

    with pytest.raises(dataclasses.FrozenInstanceError):
        write.condition = None  # type: ignore[misc]
    with pytest.raises(TypeError):
        guard.values["status"] = "x"  # type: ignore[index]


def test_put_item_is_copied_at_construction() -> None:
    item = {"pk": "a", "value": 1}
    write = PutRecord(OTHER, item)

    item["value"] = 2

    assert write.item["value"] == 1


def test_put_item_nested_values_are_copied_at_construction() -> None:
    item: dict[str, Any] = {"pk": "a", "card": {"version": 1, "tags": ["x"]}}
    write = PutRecord(OTHER, item)

    item["card"]["version"] = 2
    item["card"]["tags"].append("y")

    assert write.item["card"] == {"version": 1, "tags": ["x"]}


def test_outcome_reports_committed_only_without_a_conflict() -> None:
    assert AtomicWriteResult().committed
    assert not AtomicWriteResult(WriteConflict(index=1, reason=ConflictReason.EXISTS)).committed
