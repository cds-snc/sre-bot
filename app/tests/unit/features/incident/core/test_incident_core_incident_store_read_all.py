"""``IncidentStore.read_all`` returns every incident of the table for a batch job, and the items it could not read.

The real store runs over an in-memory record store seeded with end-state and
legacy items (the upgrade's factories); the fake is seeded with incidents and
told which ids are unreadable. Each behaviour runs against both where both can
express it: every readable incident is returned, an unreadable item is listed by
id without failing the read, and more items than the cap fail with the records
code instead of a truncated success.
"""

import pytest

from contracts.operations.status import OperationStatus
from contracts.records import READ_LIMIT_EXCEEDED
from features.incident.core.adapters.in_memory import InMemoryIncidentStore
from tests.factories.incident import record_incident_store
from tests.factories.incident_list_sheet import listed_incident
from tests.factories.legacy_upgrade import TABLE, TENANTS, end_state_item, legacy_item, records_with

pytestmark = pytest.mark.unit


async def test_every_readable_incident_is_returned_with_legacy_items_through_the_bridge() -> None:
    """An end-state item and a legacy item both come back as incidents."""
    store = record_incident_store(records_with(end_state_item("inc-a"), legacy_item("inc-b")), tenants=TENANTS, table=TABLE)

    result = await store.read_all(max_items=10)

    assert result.data is not None
    assert sorted(incident.id for incident in result.data.incidents) == ["inc-a", "inc-b"]
    assert result.data.unreadable == ()


async def test_an_unreadable_item_is_listed_and_does_not_fail_the_read() -> None:
    """A legacy status the bridge cannot map is named by id; the readable item is still returned."""
    records = records_with(end_state_item("inc-a"), legacy_item("inc-bad", status="Weird"))
    store = record_incident_store(records, tenants=TENANTS, table=TABLE)

    result = await store.read_all(max_items=10)

    assert result.data is not None
    assert [incident.id for incident in result.data.incidents] == ["inc-a"]
    assert result.data.unreadable == ("inc-bad",)


async def test_more_items_than_the_cap_fail_with_the_records_code() -> None:
    """The cap is the caller's expectation of the table's size; past it nothing is returned."""
    store = record_incident_store(records_with(end_state_item("inc-a"), end_state_item("inc-b")), tenants=TENANTS, table=TABLE)

    result = await store.read_all(max_items=1)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == READ_LIMIT_EXCEEDED
    assert result.data is None


async def test_the_fake_returns_its_seeded_incidents_and_unreadable_ids() -> None:
    """The fake answers as the real store does: incidents, unreadable ids, and the cap."""
    fake = InMemoryIncidentStore()
    fake.seed(listed_incident("id-1"))
    fake.unreadable = ["id-bad"]

    result = await fake.read_all(max_items=10)
    capped = await fake.read_all(max_items=1)

    assert result.data is not None
    assert [incident.id for incident in result.data.incidents] == ["id-1"]
    assert result.data.unreadable == ("id-bad",)
    assert capped.error_code == READ_LIMIT_EXCEEDED
