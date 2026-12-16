"""Behavior tests for IncidentStore.set_binding_card and list_bindings: the card's reference on a binding.

``set_binding_card`` is a compare-and-set on the stored card's message id (absent
when none is expected) and on the binding being active, so two writers posting a
card for the same conversation never both keep theirs, and a card is never
recorded on a binding that was replaced. A lost guard whose binding already
holds the wanted card (the caller's own write, retried) is a success; any other
is INCIDENT_RECORD_CONFLICT. ``list_bindings`` reads every binding of one
incident. The behaviour runs on the real store over InMemoryRecordStore and on
the in-memory fake; the guard's shape is read through a spy, and a backend
failure through a MagicMock RecordStore.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.records import AttributePath, ExpectedValue, RecordChange, RecordStore, RecordTable
from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.adapters.binding_items import binding_item
from features.incident.core.adapters.in_memory import InMemoryIncidentStore
from features.incident.core.domain import IncidentBinding, MessageReference
from features.incident.core.store import IncidentStore, bindings_table
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import SLACK_TENANT, binding_on, declared_incident, record_incident_store

pytestmark = pytest.mark.unit

INCIDENT_ID = "inc-1"
CHANNEL = "C0INCIDENT"
ARCHIVED_AT = datetime(2026, 10, 2, 8, 30, tzinfo=UTC)
BINDING = binding_on(CHANNEL, INCIDENT_ID)
FIRST = MessageReference(system=WorkplaceSystem.SLACK, tenant=SLACK_TENANT, conversation_id=CHANNEL, message_id="1.000001")
SECOND = replace(FIRST, message_id="1.000002")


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


@dataclass
class Seeded:
    """A store holding one created incident, and how to put a binding into it as stored."""

    store: IncidentStore
    put_binding: Callable[[IncidentBinding], None]


def _real() -> Seeded:
    records = InMemoryRecordStore()
    table = bindings_table(get_incident_core_settings().bindings_table)
    return Seeded(record_incident_store(records), lambda binding: records.put(table, binding_item(binding)) and None)


def _fake() -> Seeded:
    store = InMemoryIncidentStore()
    return Seeded(store, store.bind)


STORES: dict[str, Callable[[], Seeded]] = {"real": _real, "fake": _fake}


@pytest.fixture(params=sorted(STORES))
async def seeded(request: pytest.FixtureRequest) -> Seeded:
    """A real store or fake with one created incident bound to CHANNEL, no card yet."""
    created = STORES[request.param]()
    assert (await created.store.create(declared_incident(INCIDENT_ID))).is_success
    assert (await created.store.attach_conversation(INCIDENT_ID, BINDING)).is_success
    return created


async def _stored_binding(store: IncidentStore) -> IncidentBinding:
    listed = await store.list_bindings(INCIDENT_ID)
    assert listed.data is not None
    (binding,) = listed.data
    return binding


async def test_a_card_is_recorded_when_none_is_expected_and_none_is_stored(seeded: Seeded) -> None:
    result = await seeded.store.set_binding_card(BINDING, FIRST, expected_message_id=None)

    assert result.is_success
    assert result.data == replace(BINDING, card=FIRST)
    assert await _stored_binding(seeded.store) == replace(BINDING, card=FIRST)


async def test_a_card_is_replaced_while_the_stored_one_is_the_expected_one(seeded: Seeded) -> None:
    """A card that is gone is posted again and its reference replaced."""
    assert (await seeded.store.set_binding_card(BINDING, FIRST, expected_message_id=None)).is_success

    result = await seeded.store.set_binding_card(BINDING, SECOND, expected_message_id=FIRST.message_id)

    assert result.is_success
    assert (await _stored_binding(seeded.store)).card == SECOND


async def test_a_second_first_card_is_a_conflict_and_the_first_one_stays(seeded: Seeded) -> None:
    """Two writers that each posted a card for the conversation: only the first is kept."""
    assert (await seeded.store.set_binding_card(BINDING, FIRST, expected_message_id=None)).is_success

    result = await seeded.store.set_binding_card(BINDING, SECOND, expected_message_id=None)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INCIDENT_RECORD_CONFLICT
    assert (await _stored_binding(seeded.store)).card == FIRST


async def test_a_stale_expected_card_is_a_conflict(seeded: Seeded) -> None:
    assert (await seeded.store.set_binding_card(BINDING, FIRST, expected_message_id=None)).is_success

    result = await seeded.store.set_binding_card(BINDING, SECOND, expected_message_id="1.999999")

    assert result.error_code == ErrorCode.INCIDENT_RECORD_CONFLICT
    assert (await _stored_binding(seeded.store)).card == FIRST


async def test_a_retried_write_of_the_same_card_is_a_success(seeded: Seeded) -> None:
    """The caller's own write, retried after a lost answer, finds its card already stored."""
    assert (await seeded.store.set_binding_card(BINDING, FIRST, expected_message_id=None)).is_success

    retried = await seeded.store.set_binding_card(BINDING, FIRST, expected_message_id=None)

    assert retried.is_success
    assert retried.data == replace(BINDING, card=FIRST)


async def test_no_card_is_recorded_on_an_archived_binding(seeded: Seeded) -> None:
    """A binding replaced while its card was being posted keeps no card: the old conversation is final."""
    seeded.put_binding(replace(BINDING, archived_at=ARCHIVED_AT))

    result = await seeded.store.set_binding_card(BINDING, FIRST, expected_message_id=None)

    assert result.error_code == ErrorCode.INCIDENT_RECORD_CONFLICT
    assert (await _stored_binding(seeded.store)).card is None


async def test_a_binding_that_is_not_stored_is_not_found(seeded: Seeded) -> None:
    other = binding_on("C0OTHER", INCIDENT_ID)
    card = replace(FIRST, conversation_id="C0OTHER")

    result = await seeded.store.set_binding_card(other, card, expected_message_id=None)

    assert result.status is OperationStatus.NOT_FOUND
    assert result.error_code == ErrorCode.NOT_AN_INCIDENT


async def test_a_card_of_another_conversation_is_refused_before_any_write(seeded: Seeded) -> None:
    with pytest.raises(ValueError, match="card"):
        await seeded.store.set_binding_card(BINDING, replace(FIRST, conversation_id="C0OTHER"), expected_message_id=None)


async def test_list_bindings_returns_every_binding_of_the_incident_archived_ones_included(seeded: Seeded) -> None:
    replaced = binding_on("C0OLD", INCIDENT_ID, primary=False, archived_at=ARCHIVED_AT)
    seeded.put_binding(replaced)
    seeded.put_binding(binding_on("C0ELSE", "inc-2"))

    listed = await seeded.store.list_bindings(INCIDENT_ID)

    assert listed.is_success
    assert listed.data is not None
    assert sorted(listed.data, key=lambda binding: binding.vendor_id) == [BINDING, replaced]


async def test_list_bindings_of_an_incident_worked_only_through_the_api_is_empty(seeded: Seeded) -> None:
    assert (await seeded.store.create(declared_incident("inc-api"))).is_success

    listed = await seeded.store.list_bindings("inc-api")

    assert listed.is_success
    assert listed.data == ()


async def test_list_bindings_of_a_blank_id_is_not_an_incident(seeded: Seeded) -> None:
    listed = await seeded.store.list_bindings(" ")

    assert listed.error_code == ErrorCode.NOT_AN_INCIDENT


async def test_the_real_store_guards_on_the_stored_message_id_and_an_active_binding() -> None:
    records = GuardSpy()
    store = record_incident_store(records)
    assert (await store.create(declared_incident(INCIDENT_ID))).is_success
    assert (await store.attach_conversation(INCIDENT_ID, BINDING)).is_success
    records.guards.clear()

    await store.set_binding_card(BINDING, SECOND, expected_message_id=FIRST.message_id)

    assert records.guards == [{AttributePath("card", "message_id"): FIRST.message_id, "archived_at": None}]


async def test_list_bindings_skips_an_unknown_kind_and_fails_closed_on_an_unreadable_binding() -> None:
    records = InMemoryRecordStore()
    table = bindings_table(get_incident_core_settings().bindings_table)
    store = record_incident_store(records)
    records.put(table, binding_item(BINDING))
    records.put(table, binding_item(binding_on("C0NEXT", INCIDENT_ID, primary=False)) | {"kind": "workstream"})

    skipped = await store.list_bindings(INCIDENT_ID)

    assert skipped.data == (BINDING,)

    records.put(table, binding_item(binding_on("C0BAD", INCIDENT_ID, primary=False)) | {"primary": "yes"})

    unreadable = await store.list_bindings(INCIDENT_ID)

    assert unreadable.error_code == ErrorCode.INCIDENT_RECORD_UNREADABLE


async def test_a_store_failure_is_classified_and_names_no_card() -> None:
    records = MagicMock(spec=RecordStore)
    records.update.return_value = OperationResult.transient_error("throttled", error_code="ProvisionedThroughputExceeded")
    records.query.return_value = OperationResult.transient_error("throttled", error_code="ProvisionedThroughputExceeded")
    store = record_incident_store(records)

    written = await store.set_binding_card(BINDING, FIRST, expected_message_id=None)
    listed = await store.list_bindings(INCIDENT_ID)

    assert written.status is OperationStatus.TRANSIENT_ERROR
    assert listed.status is OperationStatus.TRANSIENT_ERROR
