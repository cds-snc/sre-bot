"""Unit tests for DynamoDBRecordStore.

Tests serialization, deserialization, and error normalisation using a
mocked DynamoDBClient — no real AWS calls are made.
"""

from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

import infrastructure.records.service as service_module
from contracts.records import (
    KeySchema,
    RecordIndex,
    RecordQuery,
    RecordTable,
    SetAttribute,
    SortCondition,
    SortOperator,
    SortOrder,
)
from infrastructure.records.service import DynamoDBRecordStore

TABLE = RecordTable(
    name="my_table",
    key=KeySchema(partition="pk", sort="sk"),
    indexes={"by_user": RecordIndex(physical_name="user-timestamp-index", key=KeySchema(partition="user", sort="timestamp"))},
)


def _make_service() -> tuple[DynamoDBRecordStore, MagicMock]:
    mock_dynamo = MagicMock()
    return DynamoDBRecordStore(dynamodb=mock_dynamo), mock_dynamo


@pytest.mark.unit
class TestDynamoDBRecordStorePut:
    """Tests for DynamoDBRecordStore.put."""

    def test_put_success(self):
        service, dynamo = _make_service()
        dynamo.put_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}

        result = service.put(TABLE, {"pk": "abc", "name": "test"})

        assert result.is_success
        assert dynamo.put_item.called

    def test_put_serializes_item(self):
        """Plain Python values are converted to DynamoDB attribute format."""
        service, dynamo = _make_service()
        dynamo.put_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}

        service.put(TABLE, {"pk": "abc", "count": 5, "active": True})

        kwargs = dynamo.put_item.call_args[1]
        item = kwargs["Item"]
        assert item["pk"] == {"S": "abc"}
        assert item["count"] == {"N": "5"}
        assert item["active"] == {"BOOL": True}

    def test_put_skips_none_values(self):
        """None-valued keys are excluded from the serialized item."""
        service, dynamo = _make_service()
        dynamo.put_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}

        service.put(TABLE, {"pk": "abc", "optional_field": None})

        item = dynamo.put_item.call_args[1]["Item"]
        assert "optional_field" not in item
        assert "pk" in item

    def test_put_propagates_error(self):
        service, dynamo = _make_service()
        dynamo.put_item.side_effect = ClientError(
            error_response={"Error": {"Code": "ResourceNotFoundException", "Message": "Table not found"}},
            operation_name="PutItem",
        )

        result = service.put(TABLE, {"pk": "abc"})

        assert not result.is_success
        assert result.error_code == "ResourceNotFoundException"


@pytest.mark.unit
class TestDynamoDBRecordStorePutIfNotExists:
    """Tests for DynamoDBRecordStore.put_if_not_exists."""

    def test_creates_item_returns_true(self):
        service, dynamo = _make_service()
        dynamo.put_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}

        result = service.put_if_not_exists(TABLE, {"pk": "abc"})

        assert result.is_success
        assert result.data is True

    def test_existing_item_returns_false(self):
        service, dynamo = _make_service()
        dynamo.put_item.side_effect = ClientError(
            error_response={
                "Error": {
                    "Code": "ConditionalCheckFailedException",
                    "Message": "Conflict",
                }
            },
            operation_name="PutItem",
        )

        result = service.put_if_not_exists(TABLE, {"pk": "abc"})

        assert result.is_success
        assert result.data is False

    def test_uses_condition_expression(self):
        service, dynamo = _make_service()
        dynamo.put_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}

        service.put_if_not_exists(TABLE, {"pk": "abc"})

        kwargs = dynamo.put_item.call_args[1]
        assert kwargs.get("ConditionExpression") == "attribute_not_exists(#pk)"
        assert kwargs.get("ExpressionAttributeNames") == {"#pk": "pk"}
        assert kwargs.get("ReturnValuesOnConditionCheckFailure") == "ALL_OLD"
        assert "_rs_write_token" in kwargs["Item"]

    def test_other_errors_propagate(self):
        service, dynamo = _make_service()
        dynamo.put_item.side_effect = ClientError(
            error_response={"Error": {"Code": "AccessDeniedException", "Message": "Access denied"}},
            operation_name="PutItem",
        )

        result = service.put_if_not_exists(TABLE, {"pk": "abc"})

        assert not result.is_success
        assert result.error_code == "AccessDeniedException"


@pytest.mark.unit
class TestDynamoDBRecordStoreGet:
    """Tests for DynamoDBRecordStore.get."""

    def test_get_returns_deserialized_item(self):
        service, dynamo = _make_service()
        dynamo.get_item.return_value = {"Item": {"pk": {"S": "abc"}, "count": {"N": "5"}}}

        result = service.get(TABLE, {"pk": "abc"})

        assert result.is_success
        assert result.data["pk"] == "abc"
        assert result.data["count"] == Decimal("5")

    def test_get_missing_item_returns_not_found(self):
        service, dynamo = _make_service()
        # DynamoDB returns empty dict (no "Item" key) when not found
        dynamo.get_item.return_value = {}

        result = service.get(TABLE, {"pk": "missing"})

        assert not result.is_success
        assert "not_found" in result.status.value

    def test_get_serializes_key(self):
        service, dynamo = _make_service()
        dynamo.get_item.return_value = {"Item": {"pk": {"S": "abc"}}}

        service.get(TABLE, {"pk": "abc"})

        key = dynamo.get_item.call_args[1]["Key"]
        assert key == {"pk": {"S": "abc"}}

    def test_get_reads_strongly_consistent(self):
        """A point read asks DynamoDB for the latest committed item, so a re-read after a write sees that write."""
        service, dynamo = _make_service()
        dynamo.get_item.return_value = {"Item": {"pk": {"S": "abc"}}}

        service.get(TABLE, {"pk": "abc"})

        assert dynamo.get_item.call_args[1]["ConsistentRead"] is True

    def test_get_propagates_dynamo_error(self):
        service, dynamo = _make_service()
        dynamo.get_item.side_effect = ClientError(
            error_response={"Error": {"Code": "AccessDeniedException", "Message": "Error"}},
            operation_name="GetItem",
        )

        result = service.get(TABLE, {"pk": "abc"})

        assert not result.is_success


@pytest.mark.unit
class TestDynamoDBRecordStoreQuery:
    """Tests for DynamoDBRecordStore.query mapping a RecordQuery onto the SDK."""

    @staticmethod
    def _paginator(dynamo: MagicMock, pages: list[dict]) -> MagicMock:
        paginator = MagicMock()
        paginator.paginate.return_value = pages
        dynamo.get_paginator.return_value = paginator
        return paginator

    def test_partition_only_uses_name_and_value_placeholders(self):
        service, dynamo = _make_service()
        paginator = self._paginator(dynamo, [{"Items": []}])

        service.query(TABLE, RecordQuery(partition="abc"))

        kwargs = paginator.paginate.call_args[1]
        assert kwargs["TableName"] == "my_table"
        assert kwargs["KeyConditionExpression"] == "#pk = :pk"
        assert kwargs["ExpressionAttributeNames"] == {"#pk": "pk"}
        assert kwargs["ExpressionAttributeValues"] == {":pk": {"S": "abc"}}
        assert kwargs["ScanIndexForward"] is True
        assert "IndexName" not in kwargs
        assert "PaginationConfig" not in kwargs

    @pytest.mark.parametrize(
        ("operator", "expression"),
        [
            (SortOperator.EQ, "#pk = :pk AND #sk = :sk"),
            (SortOperator.LT, "#pk = :pk AND #sk < :sk"),
            (SortOperator.BEGINS_WITH, "#pk = :pk AND begins_with(#sk, :sk)"),
        ],
    )
    def test_sort_condition_expression(self, operator: SortOperator, expression: str):
        service, dynamo = _make_service()
        paginator = self._paginator(dynamo, [{"Items": []}])

        service.query(TABLE, RecordQuery(partition="abc", sort=SortCondition(operator, "x")))

        kwargs = paginator.paginate.call_args[1]
        assert kwargs["KeyConditionExpression"] == expression
        assert kwargs["ExpressionAttributeNames"] == {"#pk": "pk", "#sk": "sk"}
        assert kwargs["ExpressionAttributeValues"] == {":pk": {"S": "abc"}, ":sk": {"S": "x"}}

    def test_index_maps_logical_name_to_physical_index_and_its_key(self):
        service, dynamo = _make_service()
        paginator = self._paginator(dynamo, [{"Items": []}])

        service.query(
            TABLE,
            RecordQuery(partition="alice", index="by_user", sort=SortCondition(SortOperator.LT, "2026")),
        )

        kwargs = paginator.paginate.call_args[1]
        assert kwargs["IndexName"] == "user-timestamp-index"
        assert kwargs["ExpressionAttributeNames"] == {"#pk": "user", "#sk": "timestamp"}

    def test_table_query_reads_strongly_consistent(self):
        """A query on the table's own key asks for the latest committed items."""
        service, dynamo = _make_service()
        paginator = self._paginator(dynamo, [{"Items": []}])

        service.query(TABLE, RecordQuery(partition="abc"))

        assert paginator.paginate.call_args[1]["ConsistentRead"] is True

    def test_index_query_does_not_ask_for_a_consistent_read(self):
        """A global secondary index has no strongly consistent read: DynamoDB refuses one, so none is asked."""
        service, dynamo = _make_service()
        paginator = self._paginator(dynamo, [{"Items": []}])

        service.query(TABLE, RecordQuery(partition="alice", index="by_user"))

        assert "ConsistentRead" not in paginator.paginate.call_args[1]

    def test_descending_order_and_limit(self):
        service, dynamo = _make_service()
        paginator = self._paginator(dynamo, [{"Items": []}])

        service.query(TABLE, RecordQuery(partition="abc", order=SortOrder.DESC, limit=10))

        kwargs = paginator.paginate.call_args[1]
        assert kwargs["ScanIndexForward"] is False
        assert kwargs["PaginationConfig"] == {"MaxItems": 10, "PageSize": 10}

    def test_aggregates_and_deserializes_pages(self):
        service, dynamo = _make_service()
        self._paginator(
            dynamo,
            [
                {"Items": [{"pk": {"S": "abc"}, "action": {"S": "created"}}]},
                {"Items": [{"pk": {"S": "abc"}, "action": {"S": "updated"}}]},
            ],
        )

        result = service.query(TABLE, RecordQuery(partition="abc"))

        dynamo.get_paginator.assert_called_once_with("query")
        assert result.is_success
        assert result.data == [
            {"pk": "abc", "action": "created"},
            {"pk": "abc", "action": "updated"},
        ]

    def test_limit_truncates_items_beyond_the_cap(self):
        service, dynamo = _make_service()
        self._paginator(
            dynamo,
            [{"Items": [{"pk": {"S": "abc"}, "sk": {"S": str(i)}} for i in range(3)]}],
        )

        result = service.query(TABLE, RecordQuery(partition="abc", limit=2))

        assert [item["sk"] for item in result.data] == ["0", "1"]

    def test_unknown_index_raises_before_any_sdk_call(self):
        service, dynamo = _make_service()

        with pytest.raises(ValueError, match="by_nothing"):
            service.query(TABLE, RecordQuery(partition="abc", index="by_nothing"))

        dynamo.get_paginator.assert_not_called()

    def test_query_error_propagates(self):
        service, dynamo = _make_service()
        dynamo.get_paginator.side_effect = ClientError(
            error_response={"Error": {"Code": "AccessDeniedException", "Message": "Error"}},
            operation_name="Query",
        )

        result = service.query(TABLE, RecordQuery(partition="abc"))

        assert not result.is_success
        assert result.error_code == "AccessDeniedException"


@pytest.mark.unit
class TestDynamoDBRecordStoreDelete:
    """Tests for DynamoDBRecordStore.delete."""

    def test_delete_success(self):
        service, dynamo = _make_service()
        dynamo.delete_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}

        result = service.delete(TABLE, {"pk": "abc"})

        assert result.is_success

    def test_delete_serializes_key(self):
        service, dynamo = _make_service()
        dynamo.delete_item.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}

        service.delete(TABLE, {"pk": "abc"})

        key = dynamo.delete_item.call_args[1]["Key"]
        assert key == {"pk": {"S": "abc"}}

    def test_delete_propagates_error(self):
        service, dynamo = _make_service()
        dynamo.delete_item.side_effect = ClientError(
            error_response={"Error": {"Code": "AccessDeniedException", "Message": "Error"}},
            operation_name="DeleteItem",
        )

        result = service.delete(TABLE, {"pk": "abc"})

        assert not result.is_success


@pytest.mark.unit
class TestDynamoDBRecordStoreProviderAndSdkExceptions:
    """Contract tests for provider wiring and SDK exception mapping."""

    def test_get_record_store_uses_integrations_get_aws_client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        service_module.get_record_store.cache_clear()

        dynamodb_client = MagicMock()
        get_aws_client = MagicMock(return_value=dynamodb_client)
        monkeypatch.setattr(service_module, "get_aws_client", get_aws_client, raising=False)

        try:
            service = service_module.get_record_store()
        finally:
            service_module.get_record_store.cache_clear()

        get_aws_client.assert_called_once_with("dynamodb")
        assert isinstance(service, DynamoDBRecordStore)

    def test_put_if_not_exists_conditional_client_error_returns_false(self) -> None:
        service, dynamo = _make_service()
        dynamo.put_item.side_effect = ClientError(
            error_response={
                "Error": {
                    "Code": "ConditionalCheckFailedException",
                    "Message": "condition failed",
                }
            },
            operation_name="PutItem",
        )

        result = service.put_if_not_exists(TABLE, {"pk": "abc"})

        assert result.is_success
        assert result.data is False


@pytest.mark.unit
class TestDynamoDBRecordStoreWriteToken:
    """The write token of put_if_not_exists is the store's own: no read returns it and no caller may write it."""

    TOKEN = {"_rs_write_token": {"S": "a" * 32}}

    def test_get_returns_the_item_without_the_token(self):
        service, dynamo = _make_service()
        dynamo.get_item.return_value = {"Item": {"pk": {"S": "abc"}, "sk": {"S": "1"}, **self.TOKEN}}

        result = service.get(TABLE, {"pk": "abc", "sk": "1"})

        assert result.data == {"pk": "abc", "sk": "1"}

    def test_query_returns_items_without_the_token(self):
        service, dynamo = _make_service()
        dynamo.get_paginator.return_value.paginate.return_value = [
            {"Items": [{"pk": {"S": "abc"}, "sk": {"S": "1"}, **self.TOKEN}]}
        ]

        result = service.query(TABLE, RecordQuery(partition="abc"))

        assert result.data == [{"pk": "abc", "sk": "1"}]

    def test_update_returns_the_item_without_the_token(self):
        service, dynamo = _make_service()
        dynamo.update_item.return_value = {
            "Attributes": {"pk": {"S": "abc"}, "sk": {"S": "1"}, "value": {"N": "2"}, **self.TOKEN}
        }

        result = service.update(TABLE, {"pk": "abc", "sk": "1"}, [SetAttribute("value", 2)])

        assert result.data == {"pk": "abc", "sk": "1", "value": Decimal(2)}

    @pytest.mark.parametrize("operation", ["put", "put_if_not_exists"])
    def test_a_reserved_attribute_is_refused_before_any_call(self, operation: str):
        service, dynamo = _make_service()

        with pytest.raises(ValueError, match="_rs_write_token"):
            getattr(service, operation)(TABLE, {"pk": "abc", "sk": "1", "_rs_write_token": "forged"})

        dynamo.put_item.assert_not_called()
