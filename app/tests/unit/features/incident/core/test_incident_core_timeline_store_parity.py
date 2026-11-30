"""Behavior tests both TimelineStore implementations must pass: append, replay, remove and remove of an absent entry.

Each case runs on RecordTimelineStore over InMemoryRecordStore and on
InMemoryTimelineStore, reading the stored entry ids back from each. The thread
and failure cases run on the real store alone: they concern its RecordStore.
"""

import threading
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from structlog.testing import capture_logs

from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.records import RecordStore
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.in_memory import InMemoryTimelineStore
from features.incident.core.adapters.timeline_items import captured_entry_id
from features.incident.core.domain import MessageReference, TimelineEntry
from features.incident.core.store import RecordTimelineStore, TimelineStore, timeline_table
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

INCIDENT_ID = "inc-1"
AT = datetime(2026, 10, 15, 14, 0, 0, 100, tzinfo=UTC)
TABLE = timeline_table("timeline")


def _captured(
    message_id: str = "1760536800.000100", *, incident_id: str = INCIDENT_ID, text: str = "Rolled back"
) -> TimelineEntry:
    message = MessageReference(
        system=WorkplaceSystem.SLACK, tenant="T0SLACK", conversation_id="C0INCIDENT", message_id=message_id
    )
    return TimelineEntry(
        incident_id=incident_id,
        entry_id=captured_entry_id(message),
        posted_at=AT,
        author="Jane Doe",
        text=text,
        source_message=message,
    )


class _Real:
    def __init__(self) -> None:
        self._records = InMemoryRecordStore()
        self.store: TimelineStore = RecordTimelineStore(self._records, TABLE)

    def stored(self) -> set[tuple[str, str, str]]:
        items = self._records.read_all(TABLE, max_items=100).data or []
        return {(item["incident_id"], item["entry_id"], item["text"]) for item in items}


class _Fake:
    def __init__(self) -> None:
        self.store: TimelineStore = InMemoryTimelineStore()

    def stored(self) -> set[tuple[str, str, str]]:
        assert isinstance(self.store, InMemoryTimelineStore)
        return {
            (entry.incident_id, entry.entry_id, entry.text)
            for incident_id in (INCIDENT_ID, "inc-2")
            for entry in self.store.entries(incident_id)
        }


@pytest.fixture(params=["fake", "real"])
def subject(request: pytest.FixtureRequest) -> _Real | _Fake:
    """An empty store, with a way to read what it holds."""
    return _Real() if request.param == "real" else _Fake()


def _row(entry: TimelineEntry) -> tuple[str, str, str]:
    return (entry.incident_id, entry.entry_id, entry.text)


async def _remove(store: TimelineStore, entry: TimelineEntry) -> OperationResult[None]:
    return await store.remove(entry.incident_id, posted_at=entry.posted_at, entry_id=entry.entry_id)


def test_both_implementations_serve_the_interface(subject: _Real | _Fake) -> None:
    """The fake stands in for the real store wherever the interface is taken."""
    assert isinstance(subject.store, TimelineStore)


async def test_an_appended_entry_is_returned_and_stored(subject: _Real | _Fake) -> None:
    """The caller gets the entry back and the store holds it once."""
    entry = _captured()

    result = await subject.store.append(entry)

    assert (result.is_success, result.data) == (True, entry)
    assert subject.stored() == {_row(entry)}


async def test_appending_the_same_message_again_is_a_replay_that_keeps_the_stored_entry(subject: _Real | _Fake) -> None:
    """A re-capture of a message edited since succeeds and changes nothing: the first text stays."""
    first = _captured()
    assert (await subject.store.append(first)).is_success

    result = await subject.store.append(_captured(text="Edited since"))

    assert result.is_success
    assert subject.stored() == {_row(first)}


async def test_removing_an_entry_leaves_the_others(subject: _Real | _Fake) -> None:
    """Only the named incident's entry goes: not another message's, nor another incident's of the same message."""
    entry, other, elsewhere = _captured(), _captured("1760536800.000200"), _captured(incident_id="inc-2")
    for stored in (entry, other, elsewhere):
        assert (await subject.store.append(stored)).is_success

    result = await _remove(subject.store, entry)

    assert (result.is_success, result.data) == (True, None)
    assert subject.stored() == {_row(other), _row(elsewhere)}


async def test_removing_an_absent_entry_succeeds(subject: _Real | _Fake) -> None:
    """A repeated removal, or one of a message never captured, is already done."""
    assert (await _remove(subject.store, _captured())).is_success
    assert subject.stored() == set()


async def test_a_removed_entry_can_be_captured_again(subject: _Real | _Fake) -> None:
    """Removal frees the key: the new capture is stored, with its own text."""
    entry = _captured()
    assert (await subject.store.append(entry)).is_success
    assert (await _remove(subject.store, entry)).is_success
    again = _captured(text="Rolled back, then forward")

    assert (await subject.store.append(again)).is_success

    assert subject.stored() == {_row(again)}


async def test_a_naive_time_is_refused(subject: _Real | _Fake) -> None:
    """A naive time names no entry: assuming a timezone could delete another one."""
    with pytest.raises(ValueError, match="timezone-aware"):
        await subject.store.remove(INCIDENT_ID, posted_at=AT.replace(tzinfo=None), entry_id="e-1")


@pytest.mark.parametrize("status", [OperationStatus.TRANSIENT_ERROR, OperationStatus.PERMANENT_ERROR])
async def test_a_failed_removal_is_classified_with_a_generic_message(status: OperationStatus) -> None:
    """The backend's status, code and retry hint are kept; its message is not, and the log names the incident."""
    records = MagicMock(spec=RecordStore)
    records.delete.return_value = OperationResult.error(status, message="arn:aws:...", error_code="Backend", retry_after=3)

    with capture_logs() as logs:
        result = await _remove(RecordTimelineStore(records, TABLE), _captured())

    assert (result.status, result.error_code, result.retry_after) == (status, "Backend", 3)
    assert result.message == "The incident timeline store is unavailable."
    [failed] = [log for log in logs if log["event"] == "incident_store_failed"]
    assert (failed["operation"], failed["incident_id"]) == ("remove", INCIDENT_ID)


async def test_a_missing_table_is_a_broken_store_not_an_absent_entry() -> None:
    """NOT_FOUND from the backend means no table, so the removal did not happen."""
    records = MagicMock(spec=RecordStore)
    records.delete.return_value = OperationResult.error(OperationStatus.NOT_FOUND, message="no table")

    result = await _remove(RecordTimelineStore(records, TABLE), _captured())

    assert result.status is OperationStatus.PERMANENT_ERROR


async def test_record_requests_run_off_the_event_loop_thread() -> None:
    """RecordStore is blocking, so both writes run in a worker thread."""
    threads: list[int] = []

    class _Recording(InMemoryRecordStore):
        def put_if_not_exists(self, *args: Any, **kwargs: Any) -> OperationResult:
            threads.append(threading.get_ident())
            return super().put_if_not_exists(*args, **kwargs)

        def delete(self, *args: Any, **kwargs: Any) -> OperationResult:
            threads.append(threading.get_ident())
            return super().delete(*args, **kwargs)

    store = RecordTimelineStore(_Recording(), TABLE)
    assert (await store.append(_captured())).is_success
    assert (await _remove(store, _captured())).is_success

    assert len(threads) == 2
    assert threading.get_ident() not in threads
