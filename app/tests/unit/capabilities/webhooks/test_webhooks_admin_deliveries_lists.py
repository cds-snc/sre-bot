"""Unit tests for an instance's delivery list: the last inbox items, newest first, never a payload.

Inbox items are seeded into ``InMemoryRecordStore`` in their stored shape, for two instances. Assertions
check the order, the listed fields, the bounds and that no envelope or fingerprint is returned.
"""

import dataclasses

import pytest

from capabilities.webhooks.domain.admin import DeliveryView
from capabilities.webhooks.domain.inbox import DeliveryOutcome, ItemKind, ItemState
from contracts.operations import OperationStatus
from contracts.operations.codes import ErrorCode
from tests.unit.capabilities.webhooks.admin_fakes import NOW, admin, stored_instance, stored_item

pytestmark = pytest.mark.unit


async def test_deliveries_list_newest_first_with_their_listed_fields_only() -> None:
    made = admin(
        stored_instance(),
        stored_instance("ref-2"),
        inbox=[
            stored_item("m-old", minutes_ago=30, state=ItemState.DONE, last_error=None),
            stored_item("m-new", minutes_ago=5, state=ItemState.DEAD, last_error="permanent"),
            stored_item("m-other", "ref-2", minutes_ago=1),
        ],
    )

    result = await made.service.deliveries("ref-1")

    assert result.data is not None
    assert [field.name for field in dataclasses.fields(DeliveryView)] == [
        "id",
        "received_at",
        "kind",
        "state",
        "outcome",
        "attempts",
    ]
    newest, oldest = result.data
    assert (newest.state, newest.outcome, newest.attempts, newest.kind) == (
        ItemState.DEAD,
        DeliveryOutcome.PERMANENT,
        8,
        ItemKind.EVENT,
    )
    assert newest.received_at.replace(microsecond=0) == (NOW.replace(minute=55, hour=11))
    assert (oldest.state, oldest.outcome) == (ItemState.DONE, None)
    assert "payload text" not in repr(result) and "x_custom" not in repr(result)


async def test_the_item_id_is_url_safe_and_never_the_raw_key() -> None:
    made = admin(stored_instance(), inbox=[stored_item("arn:aws:sns/m+1==")])

    result = await made.service.deliveries("ref-1")

    assert result.data is not None
    [view] = result.data
    assert view.id.replace("-", "").replace("_", "").isalnum()
    assert "ref-1" not in view.id


async def test_an_unknown_outcome_reads_as_none() -> None:
    made = admin(stored_instance(), inbox=[stored_item("m-1", last_error="a-new-outcome")])

    result = await made.service.deliveries("ref-1")

    assert result.data is not None and result.data[0].outcome is None


async def test_the_limit_defaults_and_is_bounded() -> None:
    made = admin(stored_instance(), inbox=[stored_item(f"m-{n}", minutes_ago=n + 1) for n in range(55)])

    default = await made.service.deliveries("ref-1")
    two = await made.service.deliveries("ref-1", limit=2)
    over = await made.service.deliveries("ref-1", limit=201)

    assert default.data is not None and len(default.data) == 50
    assert two.data is not None and len(two.data) == 2
    assert (over.status, over.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_REQUEST)


async def test_deliveries_of_an_unknown_instance_are_not_found() -> None:
    made = admin(stored_instance())

    result = await made.service.deliveries("ref-unknown")

    assert result.status is OperationStatus.NOT_FOUND
