"""Behavior tests for IncidentStore.replace_reference: a compare-and-set on one reference map.

A reference is replaced or removed only while the stored one names the expected
vendor id, or is absent when none is expected, so two writers racing on the same
reference never overwrite each other. A lost guard whose item already holds the
wanted reference (the caller's own write, retried) is a success; any other is
INCIDENT_RECORD_CONFLICT. The behaviour runs on the real store over
InMemoryRecordStore and on the in-memory fake; the guard's shape is read through a
spy over InMemoryRecordStore, and a backend failure through a MagicMock RecordStore.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any
from unittest.mock import MagicMock

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.records import AttributePath, ExpectedValue, RecordChange, RecordStore, RecordTable
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.in_memory import InMemoryIncidentStore
from features.incident.core.adapters.incident_items import RECORD_VERSION
from features.incident.core.domain import PostmortemMeetingReference, ReferenceKind, ReportReference
from features.incident.core.store import IncidentStore
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import declared_incident, record_incident_store, seed_legacy_incident

pytestmark = pytest.mark.unit

CHANNEL = "C0INCIDENT"
INCIDENT_ID = "inc-1"
KIND = ReferenceKind.POSTMORTEM_MEETING
FIRST = PostmortemMeetingReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="EV1", url="https://c/1")
SECOND = PostmortemMeetingReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="EV2")


class GuardSpy(InMemoryRecordStore):
    """InMemoryRecordStore that keeps the guard of every update."""

    def __init__(self) -> None:
        super().__init__()
        self.guards: list[Mapping[str, ExpectedValue] | None] = []

    def update(
        self,
        table: RecordTable,
        key: dict[str, Any],
        changes: Sequence[RecordChange],
        *,
        expected: Mapping[str, ExpectedValue] | None = None,
    ) -> OperationResult:
        self.guards.append(expected)
        return super().update(table, key, changes, expected=expected)


def _real() -> IncidentStore:
    return record_incident_store(InMemoryRecordStore())


STORES: dict[str, Callable[[], IncidentStore]] = {"real": _real, "fake": InMemoryIncidentStore}


@pytest.fixture(params=sorted(STORES))
async def store(request: pytest.FixtureRequest) -> IncidentStore:
    """A real store or fake holding one created incident with no meeting."""
    created = STORES[request.param]()
    assert (await created.create(declared_incident(INCIDENT_ID))).is_success
    return created


async def test_a_reference_is_written_when_none_is_expected_and_none_is_stored(store: IncidentStore) -> None:
    """The first booking expects no meeting and writes it; the answer and a later read agree."""
    result = await store.replace_reference(INCIDENT_ID, KIND, FIRST, expected_vendor_id=None)

    assert result.is_success
    assert result.data is not None
    assert result.data.postmortem_meeting == FIRST
    assert (await store.get(INCIDENT_ID)).data == result.data


async def test_a_reference_is_replaced_when_the_stored_one_is_expected(store: IncidentStore) -> None:
    """A follow-up expecting the stored meeting replaces it whole, url included."""
    assert (await store.replace_reference(INCIDENT_ID, KIND, FIRST, expected_vendor_id=None)).is_success

    result = await store.replace_reference(INCIDENT_ID, KIND, SECOND, expected_vendor_id="EV1")

    assert result.data is not None
    assert result.data.postmortem_meeting == SECOND


async def test_a_reference_is_removed_when_none_replaces_the_expected_one(store: IncidentStore) -> None:
    """A cancel removes the stored meeting, leaving the record without one."""
    assert (await store.replace_reference(INCIDENT_ID, KIND, FIRST, expected_vendor_id=None)).is_success

    result = await store.replace_reference(INCIDENT_ID, KIND, None, expected_vendor_id="EV1")

    assert result.is_success
    assert result.data is not None
    assert result.data.postmortem_meeting is None
    stored = (await store.get(INCIDENT_ID)).data
    assert stored is not None
    assert stored.postmortem_meeting is None


@pytest.mark.parametrize(
    ("stored", "expected"),
    [(FIRST, None), (FIRST, "EV9"), (None, "EV1")],
    ids=["stored but none expected", "another stored", "none stored but one expected"],
)
async def test_a_lost_guard_is_a_conflict_and_leaves_the_reference(
    store: IncidentStore, stored: PostmortemMeetingReference | None, expected: str | None
) -> None:
    """Another writer changed the reference since it was read: nothing is written and the caller re-reads."""
    if stored is not None:
        assert (await store.replace_reference(INCIDENT_ID, KIND, stored, expected_vendor_id=None)).is_success

    result = await store.replace_reference(INCIDENT_ID, KIND, SECOND, expected_vendor_id=expected)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INCIDENT_RECORD_CONFLICT)
    current = (await store.get(INCIDENT_ID)).data
    assert current is not None
    assert current.postmortem_meeting == stored


@pytest.mark.parametrize("wanted", [FIRST, None], ids=["replace", "remove"])
async def test_a_repeat_after_its_own_write_is_a_success(store: IncidentStore, wanted: PostmortemMeetingReference | None) -> None:
    """A retried compare-and-set finds the reference it wanted already stored, so it succeeds without writing."""
    assert (await store.replace_reference(INCIDENT_ID, KIND, FIRST, expected_vendor_id=None)).is_success
    expected = None if wanted is not None else "EV1"
    if wanted is None:
        assert (await store.replace_reference(INCIDENT_ID, KIND, None, expected_vendor_id="EV1")).is_success

    repeat = await store.replace_reference(INCIDENT_ID, KIND, wanted, expected_vendor_id=expected)

    assert repeat.is_success
    assert repeat.data is not None
    assert repeat.data.postmortem_meeting == wanted


async def test_a_missing_incident_is_not_an_incident(store: IncidentStore) -> None:
    """update never creates an item, so an unknown id is NOT_FOUND."""
    result = await store.replace_reference("inc-missing", KIND, FIRST, expected_vendor_id=None)

    assert (result.status, result.error_code) == (OperationStatus.NOT_FOUND, ErrorCode.NOT_AN_INCIDENT)


async def test_a_reference_of_another_kind_raises(store: IncidentStore) -> None:
    """Each kind takes its own reference type, so a report is never stored as the meeting."""
    report = ReportReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="1DOC")

    with pytest.raises(ValueError, match=KIND.value):
        await store.replace_reference(INCIDENT_ID, KIND, report, expected_vendor_id=None)


async def test_the_update_is_guarded_on_the_record_version_and_the_vendor_id_path() -> None:
    """The guard names the end-state version and the stored reference's vendor id, nothing else."""
    records = GuardSpy()
    store = record_incident_store(records)
    assert (await store.create(declared_incident(INCIDENT_ID))).is_success

    assert (await store.replace_reference(INCIDENT_ID, KIND, FIRST, expected_vendor_id=None)).is_success
    assert (await store.replace_reference(INCIDENT_ID, KIND, None, expected_vendor_id="EV1")).is_success

    path = AttributePath(KIND.value, "vendor_id")
    assert records.guards == [
        {"record_version": RECORD_VERSION, path: None},
        {"record_version": RECORD_VERSION, path: "EV1"},
    ]
    assert all(isinstance(key, AttributePath) for guard in records.guards for key in (guard or {}) if key != "record_version")


async def test_a_legacy_item_is_a_conflict_and_stays_unchanged() -> None:
    """An item without record_version is never patched into a mixed shape."""
    records = InMemoryRecordStore()
    seed_legacy_incident(records, CHANNEL, incident_id=INCIDENT_ID)
    store = record_incident_store(records)
    before = (await store.get(INCIDENT_ID)).data

    result = await store.replace_reference(INCIDENT_ID, KIND, FIRST, expected_vendor_id=None)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INCIDENT_RECORD_CONFLICT)
    assert (await store.get(INCIDENT_ID)).data == before


async def test_a_store_failure_is_classified_with_a_generic_message() -> None:
    """The backend's status, code and retry hint are kept; its message is not."""
    records = MagicMock(spec=RecordStore)
    records.update.return_value = OperationResult.error(
        OperationStatus.TRANSIENT_ERROR, message="throttled: arn:aws:...", error_code="Throttling", retry_after=3
    )

    result = await record_incident_store(records).replace_reference(INCIDENT_ID, KIND, FIRST, expected_vendor_id=None)

    assert (result.status, result.error_code, result.retry_after) == (OperationStatus.TRANSIENT_ERROR, "Throttling", 3)
    assert result.message == "The incident store is unavailable."
