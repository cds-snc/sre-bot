"""Behavior tests for IncidentStore.list_open_page.

The same cases run over the real store on InMemoryRecordStore and over InMemoryIncidentStore, so the
fake answers as the store does. Assertions cover the order (most recently opened first, then by id),
that a read never splits incidents opened at the same instant, and that following ``opened_before``
returns every open incident once. The record-level cases (an unreadable item, a store failure) run
over the real store alone.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from contracts.operations.result import OperationResult
from contracts.records import RecordStore
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters.in_memory import InMemoryIncidentStore
from features.incident.core.adapters.incident_items import incident_item
from features.incident.core.api import Incident, IncidentStore
from features.incident.core.store import incidents_table
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import declared_incident, incident_store_with, record_incident_store

pytestmark = pytest.mark.unit

TABLE = incidents_table("incidents")
NOON = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _opened(incident_id: str, *, hours: int = 0) -> Incident:
    return replace(declared_incident(incident_id), declared_at=NOON + timedelta(hours=hours))


def _records(*incidents: Incident) -> InMemoryRecordStore:
    records = InMemoryRecordStore()
    for incident in incidents:
        assert records.put(TABLE, incident_item(incident)).is_success
    return records


def _real(*incidents: Incident) -> IncidentStore:
    return record_incident_store(_records(*incidents), table=TABLE)


def _fake(*incidents: Incident) -> InMemoryIncidentStore:
    return incident_store_with(*incidents)


both_stores = pytest.mark.parametrize("store_with", [_real, _fake], ids=["record", "in_memory"])


async def _read_pages(store: IncidentStore, *, limit: int) -> list[list[str]]:
    pages: list[list[str]] = []
    before: datetime | None = None
    for _ in range(20):
        page = (await store.list_open_page(opened_before=before, limit=limit)).data
        assert page is not None
        pages.append([entry.incident.id for entry in page.entries])
        if page.opened_before is None:
            return pages
        before = page.opened_before
    raise AssertionError("the listing never ended")


@both_stores
async def test_pages_run_from_the_most_recently_opened_and_leave_closed_incidents_out(
    store_with: Callable[..., IncidentStore],
) -> None:
    closed = replace(_opened("closed", hours=9), status=IncidentStatus.CLOSED)
    store = store_with(_opened("a", hours=1), _opened("c", hours=3), _opened("b", hours=2), closed)

    pages = await _read_pages(store, limit=2)

    assert [incident_id for page in pages for incident_id in page] == ["c", "b", "a"]
    assert pages[0] == ["c", "b"]


@both_stores
@pytest.mark.parametrize("limit", [1, 2, 3, 4])
async def test_incidents_opened_at_the_same_instant_are_read_together_and_once(
    store_with: Callable[..., IncidentStore], limit: int
) -> None:
    store = store_with(_opened("new", hours=1), _opened("z"), _opened("m"), _opened("a"), _opened("old", hours=-1))

    pages = await _read_pages(store, limit=limit)

    assert [incident_id for page in pages for incident_id in page] == ["new", "a", "m", "z", "old"]
    assert all(page.count("a") == page.count("m") == page.count("z") for page in pages)


@both_stores
async def test_no_open_incident_is_one_empty_page(store_with: Callable[..., IncidentStore]) -> None:
    assert await _read_pages(store_with(), limit=5) == [[]]


@both_stores
async def test_a_reopened_incident_is_placed_by_when_it_was_reopened(store_with: Callable[..., IncidentStore]) -> None:
    store = store_with(replace(_opened("reopened"), status=IncidentStatus.CLOSED), _opened("newer", hours=1))
    reopened_at = NOON + timedelta(hours=2)
    assert (await store.set_status("reopened", IncidentStatus.OPEN, at=reopened_at)).is_success

    page = (await store.list_open_page(limit=5)).data

    assert page is not None
    assert [(entry.incident.id, entry.opened_at) for entry in page.entries] == [
        ("reopened", reopened_at),
        ("newer", NOON + timedelta(hours=1)),
    ]


@both_stores
async def test_a_limit_below_one_is_a_caller_error(store_with: Callable[..., IncidentStore]) -> None:
    with pytest.raises(ValueError, match="limit"):
        await store_with().list_open_page(limit=0)


async def test_an_unreadable_record_is_left_out_and_the_rest_is_still_read() -> None:
    records = _records(_opened("a"), _opened("c", hours=2))
    broken = incident_item(_opened("broken", hours=1))
    del broken["title"]
    records.put(TABLE, broken)
    store = record_incident_store(records, table=TABLE)

    pages = await _read_pages(store, limit=1)

    assert [incident_id for page in pages for incident_id in page] == ["c", "a"]


@pytest.mark.parametrize("failing_call", [0, 1])
async def test_a_store_failure_is_classified_and_never_a_short_page(failing_call: int) -> None:
    failure: OperationResult[object] = OperationResult.transient_error("raw backend text", "THROTTLED", retry_after=3)
    answers = [OperationResult.success(data=[incident_item(_opened("a"))]), failure]
    records = MagicMock(spec=RecordStore)
    records.query.side_effect = answers[1 - failing_call :]

    result = await record_incident_store(records, table=TABLE).list_open_page(limit=1)

    assert (result.status, result.error_code, result.retry_after) == (failure.status, "THROTTLED", 3)
    assert "raw backend text" not in (result.message or "")


@pytest.mark.parametrize("limit", [1, 2, 3])
@pytest.mark.parametrize("opened_at", ["not a time", "2026-12-01T12:30:00", "", "zzz"])
async def test_an_opening_time_that_cannot_be_read_never_ends_or_fails_the_listing(opened_at: str, limit: int) -> None:
    """Wherever the broken times sort, at a page's boundary or inside it, the readable incidents are each read once."""
    records = _records(_opened("a"), _opened("b", hours=1), _opened("c", hours=2))
    for incident_id in ("broken-1", "broken-2"):
        records.put(TABLE, incident_item(_opened(incident_id)) | {"opened_at": opened_at})

    pages = await _read_pages(record_incident_store(records, table=TABLE), limit=limit)

    assert [incident_id for page in pages for incident_id in page] == ["c", "b", "a"]


@pytest.mark.parametrize("limit", [1, 2, 3])
async def test_a_time_stored_in_another_form_is_read_once(limit: int) -> None:
    """A readable time the store would write differently cannot bound a page, since it sorts beside its own instant."""
    records = _records(_opened("a"), _opened("c", hours=2))
    for incident_id in ("b-1", "b-2"):
        records.put(TABLE, incident_item(_opened(incident_id)) | {"opened_at": "2026-12-01T13:00:00+00:00"})

    pages = await _read_pages(record_incident_store(records, table=TABLE), limit=limit)

    assert [incident_id for page in pages for incident_id in page] == ["c", "b-1", "b-2", "a"]
