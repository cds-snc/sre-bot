"""The legacy webhook route answers as before and then records on the instance what a delivery showed.

The production app serves the route over the pinned faked edges (``webhook_surface``). For the
observation, the app runs only svcs's own lifespan around an empty one, so the service registry the
route resolves the records store from is attached, and an in-memory records store holding the same
instance is registered in it. Assertions are the HTTP answer, the Slack post, the observed
attributes on the in-memory record and the observation's own log lines, which never carry the URL token
(the route's pinned invocation log still does, until the route is deleted).
"""

from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any

import pytest
import structlog
import svcs
from fastapi import FastAPI
from fastapi.testclient import TestClient

from capabilities.webhooks.store import instances_table
from contracts.operations import OperationResult
from contracts.records import RecordStore, RecordTable
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.integration.legacy_surface.conftest import (
    SNS_TOPIC_ARN,
    WEBHOOK_ID,
    WEBHOOK_SENDER_IP,
    SnsEdges,
    WebhookSurface,
)

pytestmark = pytest.mark.integration

TABLE = instances_table("webhooks")


class _FailingRecords(InMemoryRecordStore):
    """Answers every read with a throttling error, as an unavailable table does."""

    def get(self, table: RecordTable, key: dict[str, Any]) -> OperationResult:
        return OperationResult.transient_error(message="throttled", error_code="THROTTLED", retry_after=1)


@dataclass
class ObservedSurface:
    """The webhook surface with a service registry attached, and the records store the observation writes."""

    surface: WebhookSurface
    records: InMemoryRecordStore

    def observed(self) -> dict[str, Any]:
        """The observation attributes on the instance record."""
        item: dict[str, Any] = self.records.get(TABLE, {"id": WEBHOOK_ID}).data
        return {name: value for name, value in item.items() if name.startswith("observed_")}


def _observation_logs(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [log for log in logs if str(log["event"]).startswith(("webhook_observation", "webhook_delivery_observed"))]


async def _services_only(app: FastAPI, registry: svcs.Registry) -> AsyncIterator[None]:
    yield


def _serve_with_registry(surface: WebhookSurface, records: InMemoryRecordStore) -> Iterator[ObservedSurface]:
    surface.records.seed(upgraded=True)
    assert records.put(TABLE, {"id": WEBHOOK_ID, "channel": "C-1", "active": True, "instance_ref": "ref-1"}).is_success
    app = surface.client.app
    app.router.lifespan_context = svcs.fastapi.lifespan(_services_only)  # type: ignore[attr-defined]
    with TestClient(app, client=(WEBHOOK_SENDER_IP, 50000)) as client:  # type: ignore[arg-type]
        svcs.fastapi.get_registry(client).register_value(RecordStore, records)
        surface.client = client
        yield ObservedSurface(surface, records)


@pytest.fixture
def observed(webhook_surface: WebhookSurface) -> Iterator[ObservedSurface]:
    yield from _serve_with_registry(webhook_surface, InMemoryRecordStore())


@pytest.fixture
def failing(webhook_surface: WebhookSurface) -> Iterator[ObservedSurface]:
    yield from _serve_with_registry(webhook_surface, _FailingRecords())


def test_a_slack_shaped_delivery_is_answered_and_posted_as_before_then_observed(observed: ObservedSurface) -> None:
    with structlog.testing.capture_logs() as logs:
        response = observed.surface.post({"text": "disk usage at 91 percent", "blocks": []})

    assert (response.status_code, response.json()) == (200, {"ok": True})
    assert len(observed.surface.webhook_posts) == 1
    assert set(observed.observed()) == {"observed_slack_json_json"}
    assert _observation_logs(logs)
    assert WEBHOOK_ID not in repr(_observation_logs(logs))


@pytest.mark.parametrize(
    ("headers", "fact"),
    [({}, "observed_text_absent"), ({"content-type": "text/plain"}, "observed_text_text")],
)
def test_a_plain_text_body_is_observed_with_the_media_type_it_arrived_with(
    observed: ObservedSurface, headers: dict[str, str], fact: str
) -> None:
    response = observed.surface.post_content(b'{"text": "upptime: site is down"}', headers=headers)

    assert (response.status_code, response.json()) == (200, {"ok": True})
    assert set(observed.observed()) == {fact}


def test_a_verified_sns_delivery_records_its_topic(observed: ObservedSurface, sns: SnsEdges) -> None:
    response = observed.surface.post(sns.signer.message("SubscriptionConfirmation", message="subscribe"))

    assert response.status_code == 200
    stored = observed.observed()
    assert stored["observed_topic_arns"] == [SNS_TOPIC_ARN]
    assert "observed_aws_sns_json" in stored


def test_a_forged_sns_delivery_is_answered_as_before_and_its_topic_is_not_recorded(
    observed: ObservedSurface, sns: SnsEdges
) -> None:
    forged = {**sns.signer.message(message="spend passed 85%"), "TopicArn": "arn:aws:sns:ca-central-1:999999999999:forged"}

    response = observed.surface.post(forged)

    assert response.status_code == 500
    assert observed.observed() == {}


def test_an_unknown_inactive_or_unmatched_delivery_records_nothing(observed: ObservedSurface) -> None:
    unknown = observed.surface.post({"text": "x"}, webhook_id="not-an-instance")
    unmatched = observed.surface.post({"neither": "shape"})

    assert (unknown.status_code, unmatched.status_code) == (404, 400)
    assert observed.observed() == {}


def test_a_failing_store_leaves_the_answer_and_the_post_as_before_and_logs_a_warning(failing: ObservedSurface) -> None:
    with structlog.testing.capture_logs() as logs:
        response = failing.surface.post({"text": "disk usage at 91 percent"})

    assert (response.status_code, response.json()) == (200, {"ok": True})
    assert len(failing.surface.webhook_posts) == 1
    assert [log["log_level"] for log in logs if log["event"] == "webhook_observation_failed"] == ["warning"]
    assert _observation_logs(logs)
    assert WEBHOOK_ID not in repr(_observation_logs(logs))


def test_an_app_without_a_service_registry_answers_as_before_and_observes_nothing(webhook_surface: WebhookSurface) -> None:
    webhook_surface.records.seed()

    with structlog.testing.capture_logs() as logs:
        response = webhook_surface.post({"text": "disk usage at 91 percent"})

    assert (response.status_code, response.json()) == (200, {"ok": True})
    assert _observation_logs(logs) == []
