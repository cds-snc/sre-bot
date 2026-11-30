"""Behavior tests for build_timeline_store, the TimelineStore builder in core/api.py.

The builder runs over InMemoryRecordStore with IncidentCoreSettings built from
explicit values; an entry appended through the built store is read back from
the records, so the table name is observed to come from the settings.
"""

from datetime import UTC, datetime

import pytest

from features.incident.common.settings import IncidentCoreSettings
from features.incident.core.api import TimelineEntry, TimelineStore, build_timeline_store
from features.incident.core.store import timeline_table
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

TABLE_NAME = "timeline-under-test"
ENTRY = TimelineEntry(
    incident_id="inc-1", entry_id="e-1", posted_at=datetime(2026, 10, 15, 14, 0, tzinfo=UTC), author="U0", text="Rolled back"
)


async def test_build_returns_a_store_writing_to_the_table_named_in_the_settings() -> None:
    """The configured table, and no other, holds the appended entry."""
    records = InMemoryRecordStore()
    store = build_timeline_store(records, IncidentCoreSettings(timeline_table=TABLE_NAME))

    assert isinstance(store, TimelineStore)
    assert (await store.append(ENTRY)).is_success

    key = {"incident_id": "inc-1", "entry_key": "2026-10-15T14:00:00.000000+00:00#e-1"}
    assert records.get(timeline_table(TABLE_NAME), key).is_success
    assert not records.get(timeline_table("sre_bot_incident_timeline"), key).is_success
