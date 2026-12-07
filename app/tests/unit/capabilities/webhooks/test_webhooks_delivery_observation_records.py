"""Unit tests for recording a delivery observation on the instance record.

Records live in the in-memory store, resolved through a fake service resolver; a subclass of the
store counts writes and can fail or act first as a concurrent writer. Assertions are on the stored
record, the write count and the captured log events, which are also checked for the URL token.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

import pytest
import structlog

from capabilities.webhooks.api import DeliveryShape, observe_delivery
from capabilities.webhooks.service import observation_slots
from capabilities.webhooks.settings import get_webhooks_settings
from capabilities.webhooks.store import instances_table
from contracts.operations import OperationResult, OperationStatus
from contracts.records import ExpectedValue, RecordChange, RecordStore, RecordTable
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.services import FakeServiceResolver
from tests.unit.capabilities.webhooks.conftest import install_webhooks_files

pytestmark = pytest.mark.unit

TABLE = instances_table("webhooks")
URL_TOKEN = "token-secret-url-1"
TOPIC = "arn:aws:sns:ca-central-1:123456789012:sre-alerts"


class _Records(InMemoryRecordStore):
    """Counts reads and writes; can fail a read or a write, raise, or let another writer act first."""

    def __init__(self) -> None:
        super().__init__()
        self.reads = 0
        self.writes = 0
        self.read_failure: OperationResult | None = None
        self.write_failure: OperationResult | None = None
        self.raise_on_read: Exception | None = None
        self.before_update: Callable[[], None] | None = None

    def get(self, table: RecordTable, key: dict[str, Any]) -> OperationResult:
        self.reads += 1
        if self.raise_on_read is not None:
            raise self.raise_on_read
        if self.read_failure is not None:
            return self.read_failure
        return super().get(table, key)

    def update(
        self,
        table: RecordTable,
        key: dict[str, Any],
        changes: Sequence[RecordChange],
        *,
        expected: Mapping[str, ExpectedValue] | None = None,
    ) -> OperationResult:
        if self.before_update is not None:
            hook, self.before_update = self.before_update, None
            hook()
        if self.write_failure is not None:
            return self.write_failure
        result = super().update(table, key, changes, expected=expected)
        if result.is_success and result.data is not None:
            self.writes += 1
        return result


def _records(**attributes: Any) -> _Records:
    records = _Records()
    assert records.put(TABLE, {"id": URL_TOKEN, "channel": "C-1", "active": True, **attributes}).is_success
    return records


def _observe(records: RecordStore, shape: DeliveryShape, content_type: str | None, topic_arn: str | None = None) -> None:
    observe_delivery(FakeServiceResolver({RecordStore: records}), URL_TOKEN, shape, content_type, topic_arn)


def _stored(records: RecordStore) -> dict[str, Any]:
    item: dict[str, Any] = records.get(TABLE, {"id": URL_TOKEN}).data
    return item


def _no_token(logs: list[dict[str, Any]]) -> None:
    assert URL_TOKEN not in repr(logs)


def test_a_delivery_is_recorded_once_and_a_repeat_writes_nothing() -> None:
    records = _records(instance_ref="ref-1")

    with structlog.testing.capture_logs() as logs:
        _observe(records, DeliveryShape.SLACK_JSON, "application/json")
        _observe(records, DeliveryShape.SLACK_JSON, "application/json; charset=utf-8")

    assert records.writes == 1
    assert "observed_slack_json_json" in _stored(records)
    observed = [log for log in logs if log["event"] == "webhook_delivery_observed"]
    assert observed == [
        {
            "event": "webhook_delivery_observed",
            "log_level": "info",
            "instance_ref": "ref-1",
            "fact": "observed_slack_json_json",
            "topic_added": False,
        }
    ]
    _no_token(logs)


def test_a_record_without_instance_ref_is_observed_and_logged_without_one() -> None:
    records = _records()

    with structlog.testing.capture_logs() as logs:
        _observe(records, DeliveryShape.TEXT, None)

    assert "observed_text_absent" in _stored(records)
    assert [log["instance_ref"] for log in logs if log["event"] == "webhook_delivery_observed"] == [None]
    _no_token(logs)


def test_an_sns_delivery_records_its_topic_and_a_second_topic_is_added() -> None:
    records = _records(instance_ref="ref-1")
    other = TOPIC.replace("sre-alerts", "budget-alerts")

    _observe(records, DeliveryShape.AWS_SNS, "text/plain; charset=UTF-8", TOPIC)
    _observe(records, DeliveryShape.AWS_SNS, "text/plain", other)
    _observe(records, DeliveryShape.AWS_SNS, "text/plain", TOPIC)

    stored = _stored(records)
    assert stored["observed_topic_arns"] == [TOPIC, other]
    assert stored["observed_topic_revision"] == 2
    assert "observed_aws_sns_text" in stored
    assert records.writes == 2


def test_the_raw_content_type_and_no_payload_value_reach_the_record() -> None:
    records = _records(instance_ref="ref-1")

    _observe(records, DeliveryShape.SLACK_JSON, "application/vnd.sender-secret+json; boundary=leak")

    stored = _stored(records)
    added = {name: value for name, value in stored.items() if name.startswith("observed_")}
    assert list(added) == ["observed_slack_json_other"]
    assert "sender-secret" not in repr(stored) and "leak" not in repr(stored)


def test_a_concurrent_writer_that_records_the_same_fact_first_leaves_one_write() -> None:
    records = _records(instance_ref="ref-1")
    records.before_update = lambda: _observe(records, DeliveryShape.SLACK_JSON, "application/json")

    with structlog.testing.capture_logs() as logs:
        _observe(records, DeliveryShape.SLACK_JSON, "application/json")

    assert records.writes == 1
    assert [log["reason"] for log in logs if log["event"] == "webhook_observation_skipped"] == ["guard_lost"]


def test_a_missing_record_is_never_created() -> None:
    records = _Records()

    _observe(records, DeliveryShape.SLACK_JSON, "application/json")

    assert records.get(TABLE, {"id": URL_TOKEN}).status is OperationStatus.NOT_FOUND
    assert records.writes == 0


@pytest.mark.parametrize("failing", ["read", "write"])
def test_a_store_failure_is_logged_at_warning_and_not_raised(failing: str) -> None:
    records = _records(instance_ref="ref-1")
    failure = OperationResult.transient_error(message="throttled", error_code="THROTTLED", retry_after=1)
    if failing == "read":
        records.read_failure = failure
    else:
        records.write_failure = failure

    with structlog.testing.capture_logs() as logs:
        _observe(records, DeliveryShape.SLACK_JSON, "application/json")

    failed = [log for log in logs if log["event"] == "webhook_observation_failed"]
    assert len(failed) == 1
    assert failed[0]["log_level"] == "warning"
    assert failed[0]["error_code"] == "THROTTLED"
    _no_token(logs)


def test_an_exception_is_logged_at_warning_and_not_raised() -> None:
    records = _records(instance_ref="ref-1")
    records.raise_on_read = RuntimeError(f"boom for {URL_TOKEN}")

    with structlog.testing.capture_logs() as logs:
        _observe(records, DeliveryShape.SLACK_JSON, "application/json")

    failed = [log for log in logs if log["event"] == "webhook_observation_failed"]
    assert [(log["log_level"], log["error_type"]) for log in failed] == [("warning", "RuntimeError")]
    _no_token(logs)


def test_an_unresolvable_store_is_logged_at_warning_and_not_raised() -> None:
    with structlog.testing.capture_logs() as logs:
        observe_delivery(FakeServiceResolver({}), URL_TOKEN, DeliveryShape.SLACK_JSON, "application/json", None)

    assert [log["event"] for log in logs if log["log_level"] == "warning"] == ["webhook_observation_failed"]
    _no_token(logs)


def test_with_every_slot_busy_an_observation_is_skipped_without_reading(tmp_path: Any) -> None:
    install_webhooks_files(tmp_path, base="[webhooks]\nobservation_max_in_flight = 2\n")
    records = _records(instance_ref="ref-1")
    slots = observation_slots(get_webhooks_settings().observation_max_in_flight)
    held = [slots.acquire(blocking=False) for _ in range(2)]
    try:
        with structlog.testing.capture_logs() as logs:
            _observe(records, DeliveryShape.SLACK_JSON, "application/json")
    finally:
        for _ in held:
            slots.release()

    assert held == [True, True]
    assert records.reads == 0
    assert [log["reason"] for log in logs if log["event"] == "webhook_observation_skipped"] == ["busy"]
    _observe(records, DeliveryShape.SLACK_JSON, "application/json")
    assert records.writes == 1


def test_the_observation_bounds_are_settings_with_defaults() -> None:
    settings = get_webhooks_settings()

    assert (
        settings.observation_max_in_flight,
        settings.observation_max_topic_arns,
        settings.observation_max_topic_arn_chars,
    ) == (4, 10, 320)
