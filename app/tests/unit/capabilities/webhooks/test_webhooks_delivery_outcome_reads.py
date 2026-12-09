"""Unit tests for the stored delivery outcome: a closed set on write, a tolerant read.

Inbox records are built in their stored shape and read back through ``inbox_item``; the log line is
captured with structlog's testing helper.
"""

import pytest
from structlog.testing import capture_logs

from capabilities.webhooks.domain.inbox import DeliveryOutcome
from capabilities.webhooks.store import inbox_item
from tests.unit.capabilities.webhooks.admin_fakes import stored_item

pytestmark = pytest.mark.unit


def test_the_outcomes_are_the_values_the_processor_writes() -> None:
    assert {outcome.value for outcome in DeliveryOutcome} == {
        "transient",
        "attempts",
        "instance_not_found",
        "instance_disabled",
        "permanent",
        "unmatched",
        "render_failed",
    }


def test_a_known_outcome_reads_as_its_member() -> None:
    assert inbox_item(stored_item("m-1", last_error="unmatched")).last_error is DeliveryOutcome.UNMATCHED


def test_an_unknown_outcome_reads_as_none_and_is_logged() -> None:
    with capture_logs() as logs:
        item = inbox_item(stored_item("m-1", last_error="from-a-newer-release"))

    assert item.last_error is None
    assert [entry["event"] for entry in logs] == ["webhook_delivery_outcome_unknown"]
