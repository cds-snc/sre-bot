"""Unit tests for replaying a dead or render_failed inbox item.

Inbox items are seeded into ``InMemoryRecordStore``; the item id is taken from the delivery list, as a
caller would. A store subclass interleaves another writer's change ahead of the guarded replace, so the
replay reads the item again, up to its bound. Assertions read the stored item after the replay and the
audit events recorded.
"""

from typing import Any

import pytest

from capabilities.audit.api import AuditOutcome
from capabilities.webhooks.domain.inbox import ItemState, item_key
from capabilities.webhooks.settings import get_webhooks_settings
from contracts.operations import OperationStatus
from contracts.operations.codes import ErrorCode
from contracts.records import SetAttribute
from tests.unit.capabilities.webhooks.admin_fakes import (
    CALLER,
    INBOX,
    NOW,
    Admin,
    Interleaved,
    admin,
    stored_instance,
    stored_item,
)

pytestmark = pytest.mark.unit


async def _id(made: Admin, ref: str = "ref-1") -> str:
    listed = await made.service.deliveries(ref)
    assert listed.data is not None
    return listed.data[0].id


def _stored(made: Admin, ref: str, delivery_id: str) -> dict[str, Any]:
    result = made.records.get(INBOX, {"item_key": item_key(ref, delivery_id)})
    assert isinstance(result.data, dict)
    return result.data


@pytest.mark.parametrize(("state", "outcome"), [(ItemState.DEAD, "attempts"), (ItemState.RENDER_FAILED, "render_failed")])
async def test_a_replay_makes_the_item_due_now_with_its_attempts_reset_and_its_progress_kept(
    state: ItemState, outcome: str
) -> None:
    made = admin(stored_instance(), inbox=[stored_item("m-1", state=state, last_error=outcome)])

    result = await made.service.replay(CALLER, "ref-1", await _id(made))

    stored = _stored(made, "ref-1", "m-1")
    assert result.is_success and result.data is not None and result.data.state is ItemState.RETRY
    assert (stored["state"], stored["attempts"], stored["due_at"], stored["due"]) == ("retry", 0, int(NOW.timestamp()), "due")
    assert stored["expires_at"] == int(NOW.timestamp()) + get_webhooks_settings().inbox_ttl_seconds
    assert stored["done_targets"] == ["post:slack:T1:C1"]
    assert "last_error" not in stored
    [event] = made.audit.events
    assert (event.action, event.outcome, event.target.id) == ("webhooks.delivery.replay", AuditOutcome.APPLIED, "ref-1")


@pytest.mark.parametrize("state", [ItemState.DONE, ItemState.RETRY])
async def test_an_item_that_is_not_dead_or_render_failed_is_refused(state: ItemState) -> None:
    made = admin(stored_instance(), inbox=[stored_item("m-1", state=state, last_error=None)])

    result = await made.service.replay(CALLER, "ref-1", await _id(made))

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_STATE)
    assert _stored(made, "ref-1", "m-1")["state"] == state.value
    assert [(event.outcome, event.error_code) for event in made.audit.events] == [(AuditOutcome.REFUSED, ErrorCode.INVALID_STATE)]


async def test_another_instances_item_cannot_be_addressed() -> None:
    """The key is built from the path's instance: the other instance's id names no item under ref-1."""
    made = admin(stored_instance(), stored_instance("ref-2"), inbox=[stored_item("m-2", "ref-2")])

    result = await made.service.replay(CALLER, "ref-1", await _id(made, "ref-2"))

    assert result.status is OperationStatus.NOT_FOUND
    assert _stored(made, "ref-2", "m-2")["state"] == "dead"


@pytest.mark.parametrize("item_id", ["not base64 !", "bm8tc3VjaA"])
async def test_an_undecodable_or_unknown_item_id_is_not_found(item_id: str) -> None:
    made = admin(stored_instance())

    result = await made.service.replay(CALLER, "ref-1", item_id)

    assert result.status is OperationStatus.NOT_FOUND


async def test_a_replay_that_loses_its_guard_reads_the_item_again_and_replays_it() -> None:
    """Another writer touches the item's owner between the read and the replace; the second read replays it."""
    records = Interleaved([SetAttribute("owner", "sweeper-1")])
    made = admin(stored_instance(), inbox=[stored_item("m-1")], records=records)

    result = await made.service.replay(CALLER, "ref-1", await _id(made))

    assert result.is_success and result.data is not None and result.data.state is ItemState.RETRY
    assert (records.guarded_updates, _stored(made, "ref-1", "m-1")["state"]) == (2, "retry")
    assert [event.outcome for event in made.audit.events] == [AuditOutcome.APPLIED]


async def test_a_replay_whose_item_was_finished_meanwhile_is_refused_as_invalid_state() -> None:
    records = Interleaved([SetAttribute("state", "done")])
    made = admin(stored_instance(), inbox=[stored_item("m-1")], records=records)

    result = await made.service.replay(CALLER, "ref-1", await _id(made))

    assert result.error_code == ErrorCode.INVALID_STATE
    assert _stored(made, "ref-1", "m-1")["state"] == "done"


async def test_a_replay_is_a_write_conflict_past_its_attempts() -> None:
    attempts = get_webhooks_settings().admin_write_attempts
    records = Interleaved(lambda n: [SetAttribute("owner", f"sweeper-{n}")], times=attempts)
    made = admin(stored_instance(), inbox=[stored_item("m-1")], records=records)

    result = await made.service.replay(CALLER, "ref-1", await _id(made))

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.WRITE_CONFLICT)
    assert (records.guarded_updates, _stored(made, "ref-1", "m-1")["state"]) == (attempts, "dead")
    assert [(event.outcome, event.error_code) for event in made.audit.events] == [
        (AuditOutcome.REFUSED, ErrorCode.WRITE_CONFLICT)
    ]
