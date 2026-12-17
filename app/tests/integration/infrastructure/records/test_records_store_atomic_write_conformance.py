"""Atomic write conformance suite shared by the in-memory fake and the DynamoDB store.

Every case runs against both implementations through the parametrized
``any_record_store`` fixture, on two tables (a sort-keyed table and a
partition-only claims table) so writes span tables. A committed batch is read
back through ``get``; a conflicting batch is checked for its reported index
and reason and for having written nothing, including the items whose own
conditions held (the partial-conflict case).
"""

from typing import Any

import pytest

from contracts.operations.status import OperationStatus
from contracts.records import (
    AtomicWriteResult,
    AttributePath,
    ConflictReason,
    Expected,
    IncrementAttribute,
    MustNotExist,
    PutRecord,
    RecordStore,
    RecordTable,
    SetAttribute,
    UpdateRecord,
    WriteConflict,
)

from .conftest import RECORDS_CLAIMS_TABLE as CLAIMS
from .conftest import RECORDS_TEST_TABLE as TABLE

pytestmark = pytest.mark.integration

PERSON = {"pk": "person#1", "sk": "profile"}
CLAIM = {"claim": "slack#T1#U1"}


def _stored(store: RecordStore, table: RecordTable, key: dict[str, Any]) -> dict[str, Any] | None:
    result = store.get(table, key)
    if result.status is OperationStatus.NOT_FOUND:
        return None
    assert result.is_success
    return dict(result.data)


def _outcome(store: RecordStore, writes: list[Any]) -> AtomicWriteResult:
    result = store.write_atomically(writes)
    assert result.is_success, result.message
    assert isinstance(result.data, AtomicWriteResult)
    return result.data


def _seed_person(store: RecordStore, **attributes: Any) -> None:
    assert store.put(TABLE, {**PERSON, **attributes}).is_success


class TestCommitted:
    """A batch whose conditions all hold writes every item."""

    def test_claim_and_link_across_two_tables(self, any_record_store: RecordStore) -> None:
        _seed_person(any_record_store, accounts=0)

        outcome = _outcome(
            any_record_store,
            [
                PutRecord(CLAIMS, {**CLAIM, "person": "person#1"}, MustNotExist()),
                UpdateRecord(TABLE, PERSON, [IncrementAttribute("accounts", 1)], expected={"accounts": 0}),
            ],
        )

        assert outcome == AtomicWriteResult()
        assert outcome.committed
        assert _stored(any_record_store, CLAIMS, CLAIM) == {**CLAIM, "person": "person#1"}
        assert _stored(any_record_store, TABLE, PERSON) == {**PERSON, "accounts": 1}

    def test_unconditional_put_overwrites(self, any_record_store: RecordStore) -> None:
        _seed_person(any_record_store, name="old")

        _outcome(any_record_store, [PutRecord(TABLE, {**PERSON, "name": "new"})])

        assert _stored(any_record_store, TABLE, PERSON) == {**PERSON, "name": "new"}

    def test_put_guarded_on_an_absent_attribute_creates_the_item(self, any_record_store: RecordStore) -> None:
        outcome = _outcome(any_record_store, [PutRecord(CLAIMS, {**CLAIM, "v": 1}, Expected({"v": None}))])

        assert outcome.committed
        assert _stored(any_record_store, CLAIMS, CLAIM) == {**CLAIM, "v": 1}

    def test_put_guarded_on_a_nested_attribute(self, any_record_store: RecordStore) -> None:
        _seed_person(any_record_store, card={"version": 2})

        outcome = _outcome(
            any_record_store,
            [PutRecord(TABLE, {**PERSON, "card": {"version": 3}}, Expected({AttributePath("card", "version"): 2}))],
        )

        assert outcome.committed
        assert _stored(any_record_store, TABLE, PERSON) == {**PERSON, "card": {"version": 3}}


class TestConflicts:
    """A failing condition reports its item and reason, and nothing is written."""

    def test_put_on_an_existing_item_reports_exists(self, any_record_store: RecordStore) -> None:
        assert any_record_store.put(CLAIMS, {**CLAIM, "person": "person#2"}).is_success

        outcome = _outcome(any_record_store, [PutRecord(CLAIMS, {**CLAIM, "person": "person#1"}, MustNotExist())])

        assert outcome == AtomicWriteResult(WriteConflict(index=0, reason=ConflictReason.EXISTS))
        assert not outcome.committed
        assert _stored(any_record_store, CLAIMS, CLAIM) == {**CLAIM, "person": "person#2"}

    def test_partial_conflict_writes_nothing(self, any_record_store: RecordStore) -> None:
        assert any_record_store.put(CLAIMS, {**CLAIM, "person": "person#2"}).is_success
        _seed_person(any_record_store, accounts=0)
        other = {"pk": "person#3", "sk": "profile"}

        outcome = _outcome(
            any_record_store,
            [
                PutRecord(TABLE, {**other, "name": "c"}, MustNotExist()),
                UpdateRecord(TABLE, PERSON, [IncrementAttribute("accounts", 1)], expected={"accounts": 0}),
                PutRecord(CLAIMS, {**CLAIM, "person": "person#1"}, MustNotExist()),
            ],
        )

        assert outcome.conflict == WriteConflict(index=2, reason=ConflictReason.EXISTS)
        assert _stored(any_record_store, TABLE, other) is None
        assert _stored(any_record_store, TABLE, PERSON) == {**PERSON, "accounts": 0}
        assert _stored(any_record_store, CLAIMS, CLAIM) == {**CLAIM, "person": "person#2"}

    def test_update_of_a_missing_item_reports_missing(self, any_record_store: RecordStore) -> None:
        outcome = _outcome(
            any_record_store,
            [
                PutRecord(CLAIMS, CLAIM, MustNotExist()),
                UpdateRecord(TABLE, PERSON, [SetAttribute("name", "x")]),
            ],
        )

        assert outcome.conflict == WriteConflict(index=1, reason=ConflictReason.MISSING)
        assert _stored(any_record_store, CLAIMS, CLAIM) is None
        assert _stored(any_record_store, TABLE, PERSON) is None

    def test_update_with_an_unmet_guard_reports_guard(self, any_record_store: RecordStore) -> None:
        _seed_person(any_record_store, status="linked")

        outcome = _outcome(
            any_record_store,
            [UpdateRecord(TABLE, PERSON, [SetAttribute("status", "new")], expected={"status": "open"})],
        )

        assert outcome.conflict == WriteConflict(index=0, reason=ConflictReason.GUARD)
        assert _stored(any_record_store, TABLE, PERSON) == {**PERSON, "status": "linked"}

    def test_put_with_an_unmet_guard_reports_guard(self, any_record_store: RecordStore) -> None:
        _seed_person(any_record_store, version=2)

        outcome = _outcome(any_record_store, [PutRecord(TABLE, {**PERSON, "version": 3}, Expected({"version": 1}))])

        assert outcome.conflict == WriteConflict(index=0, reason=ConflictReason.GUARD)
        assert _stored(any_record_store, TABLE, PERSON) == {**PERSON, "version": 2}

    def test_put_guarded_on_a_value_misses_an_absent_item(self, any_record_store: RecordStore) -> None:
        outcome = _outcome(any_record_store, [PutRecord(CLAIMS, {**CLAIM, "v": 2}, Expected({"v": 1}))])

        assert outcome.conflict == WriteConflict(index=0, reason=ConflictReason.GUARD)
        assert _stored(any_record_store, CLAIMS, CLAIM) is None

    def test_the_first_failing_item_is_reported(self, any_record_store: RecordStore) -> None:
        assert any_record_store.put(CLAIMS, CLAIM).is_success
        _seed_person(any_record_store, status="linked")

        outcome = _outcome(
            any_record_store,
            [
                UpdateRecord(TABLE, PERSON, [SetAttribute("status", "x")], expected={"status": "open"}),
                PutRecord(CLAIMS, CLAIM, MustNotExist()),
            ],
        )

        assert outcome.conflict == WriteConflict(index=0, reason=ConflictReason.GUARD)


def test_invalid_batch_raises_before_any_write(any_record_store: RecordStore) -> None:
    with pytest.raises(ValueError):
        any_record_store.write_atomically([PutRecord(CLAIMS, CLAIM), PutRecord(CLAIMS, CLAIM)])

    assert _stored(any_record_store, CLAIMS, CLAIM) is None
