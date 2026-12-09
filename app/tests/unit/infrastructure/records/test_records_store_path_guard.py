"""Behavior tests for an update guarded on a nested attribute path, on both record stores.

The DynamoDB store is driven through a ``MagicMock`` client that captures the one
``update_item`` call, so the test asserts the condition's document path and its
name placeholders. The in-memory store runs the same guards for real: an equal
nested value applies the update, another value leaves the item as it was, and
``None`` holds when the map or the field is absent or null.
"""

from typing import Any
from unittest.mock import MagicMock

import pytest

from contracts.records import AttributePath, ExpectedValue, KeySchema, RecordTable, RemoveAttribute, SetAttribute
from infrastructure.records.in_memory import InMemoryRecordStore
from infrastructure.records.service import DynamoDBRecordStore

TABLE = RecordTable(name="incidents", key=KeySchema(partition="id"))
KEY = {"id": "inc-1"}
VENDOR_ID = AttributePath("meeting", "vendor_id")

pytestmark = pytest.mark.unit


def test_dynamodb_renders_a_path_guard_as_a_document_path_of_placeholders() -> None:
    dynamo = MagicMock()
    dynamo.update_item.return_value = {"Attributes": {"id": {"S": "inc-1"}}}
    store = DynamoDBRecordStore(dynamodb=dynamo)

    store.update(TABLE, KEY, [RemoveAttribute("meeting")], expected={"record_version": 2, VENDOR_ID: "EV1"})

    kwargs = dynamo.update_item.call_args.kwargs
    assert kwargs["ConditionExpression"] == "attribute_exists(#pk) AND #e0 = :e0 AND #e1_0.#e1_1 = :e1"
    assert kwargs["ExpressionAttributeNames"]["#e1_0"] == "meeting"
    assert kwargs["ExpressionAttributeNames"]["#e1_1"] == "vendor_id"
    assert "#e1" not in kwargs["ExpressionAttributeNames"]
    assert kwargs["ExpressionAttributeValues"][":e1"] == {"S": "EV1"}


def test_dynamodb_renders_an_absent_path_guard() -> None:
    dynamo = MagicMock()
    dynamo.update_item.return_value = {"Attributes": {"id": {"S": "inc-1"}}}
    store = DynamoDBRecordStore(dynamodb=dynamo)

    store.update(TABLE, KEY, [SetAttribute("status", "open")], expected={VENDOR_ID: None})

    kwargs = dynamo.update_item.call_args.kwargs
    assert kwargs["ConditionExpression"] == (
        "attribute_exists(#pk) AND (attribute_not_exists(#e0_0.#e0_1) OR #e0_0.#e0_1 = :null)"
    )
    assert kwargs["ExpressionAttributeValues"][":null"] == {"NULL": True}


def test_dynamodb_keeps_a_dotted_plain_name_as_one_attribute() -> None:
    dynamo = MagicMock()
    dynamo.update_item.return_value = {"Attributes": {"id": {"S": "inc-1"}}}
    store = DynamoDBRecordStore(dynamodb=dynamo)

    store.update(TABLE, KEY, [SetAttribute("status", "open")], expected={"odd.name": "x"})

    kwargs = dynamo.update_item.call_args.kwargs
    assert kwargs["ConditionExpression"] == "attribute_exists(#pk) AND #e0 = :e0"
    assert kwargs["ExpressionAttributeNames"]["#e0"] == "odd.name"


def _seeded(item: dict[str, Any]) -> InMemoryRecordStore:
    store = InMemoryRecordStore()
    store.put(TABLE, {"id": "inc-1", **item})
    return store


@pytest.mark.parametrize(
    ("item", "expected", "applies"),
    [
        ({"meeting": {"vendor_id": "EV1"}}, "EV1", True),
        ({"meeting": {"vendor_id": "EV2"}}, "EV1", False),
        ({}, "EV1", False),
        ({}, None, True),
        ({"meeting": {"url": "https://x"}}, None, True),
        ({"meeting": {"vendor_id": None}}, None, True),
        ({"meeting": {"vendor_id": "EV1"}}, None, False),
        ({"meeting": "not a map"}, "EV1", False),
    ],
    ids=[
        "equal",
        "other value",
        "absent map",
        "absent map is None",
        "absent field is None",
        "null field is None",
        "present is not None",
        "not a map",
    ],
)
def test_in_memory_store_applies_the_update_only_when_the_nested_guard_holds(
    item: dict[str, Any], expected: ExpectedValue, applies: bool
) -> None:
    store = _seeded(item)

    result = store.update(TABLE, KEY, [SetAttribute("status", "done")], expected={VENDOR_ID: expected})

    assert result.is_success
    assert (result.data is not None) is applies
    stored = store.get(TABLE, KEY).data
    assert stored is not None
    assert (stored.get("status") == "done") is applies
