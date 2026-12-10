"""The legacy webhook route applies the SNS sender-account floor and audits each subscription change.

The production app serves the route over the pinned faked edges (``webhook_surface``, ``sns``), with
real SNS signatures. The ``sns`` fixture lists the test topic's account; a message from another account
is signed by the same test key under a topic in an unlisted account, so it passes the signature check
and reaches the floor. For the audit record, the app runs only svcs's own lifespan so the route can
resolve the records store, an in-memory store registered in it. Assertions are the HTTP answer, the
SubscribeURL fetches, the ops messages and the stored audit item, which never names the URL token.
"""

from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
import svcs
from fastapi import FastAPI
from fastapi.testclient import TestClient

from capabilities.audit.settings import get_audit_settings
from capabilities.audit.store import audit_table
from contracts.records import RecordQuery, RecordStore
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.integration.legacy_surface.conftest import (
    SNS_TOPIC_ARN,
    WEBHOOK_ID,
    WEBHOOK_SENDER_IP,
    SnsEdges,
    WebhookSurface,
)

pytestmark = pytest.mark.integration

UNLISTED_TOPIC = SNS_TOPIC_ARN.replace(SNS_TOPIC_ARN.split(":")[4], "2" * 12)


async def _services_only(app: FastAPI, registry: svcs.Registry) -> AsyncIterator[None]:
    yield


@pytest.fixture
def audited(webhook_surface: WebhookSurface) -> Iterator[InMemoryRecordStore]:
    """Serve the route with a service registry holding an in-memory records store; yield that store."""
    records = InMemoryRecordStore()
    app = webhook_surface.client.app
    app.router.lifespan_context = svcs.fastapi.lifespan(_services_only)  # type: ignore[attr-defined]
    with TestClient(app, client=(WEBHOOK_SENDER_IP, 50000)) as client:  # type: ignore[arg-type]
        svcs.fastapi.get_registry(client).register_value(RecordStore, records)
        webhook_surface.client = client
        yield records


def _audit_items(records: InMemoryRecordStore, instance_ref: str) -> list[dict[str, Any]]:
    stored = records.query(
        audit_table(get_audit_settings().table_name), RecordQuery(partition=f"webhook_instance#{instance_ref}")
    )
    assert stored.is_success
    return list(stored.data or [])


@pytest.mark.parametrize("message_type", ["SubscriptionConfirmation", "UnsubscribeConfirmation"])
def test_an_unlisted_subscription_is_refused_with_403_and_never_fetched(
    webhook_surface: WebhookSurface, sns: SnsEdges, message_type: str
) -> None:
    webhook_surface.records.seed(upgraded=True)

    response = webhook_surface.post(sns.signer.message(message_type, message="subscribe", topic_arn=UNLISTED_TOPIC))

    assert response.status_code == 403
    assert sns.subscribe_requests == []
    assert webhook_surface.webhook_posts == []
    [ops_message] = webhook_surface.ops_messages
    assert "2" * 12 in ops_message
    assert "token-1" not in ops_message
    assert WEBHOOK_ID not in ops_message


@pytest.mark.parametrize(
    ("message_type", "action", "fetches"),
    [
        ("SubscriptionConfirmation", "webhooks.subscription.confirm", 1),
        ("UnsubscribeConfirmation", "webhooks.subscription.delete", 0),
    ],
)
def test_a_listed_subscription_change_is_answered_then_audited_under_the_instance(
    webhook_surface: WebhookSurface,
    sns: SnsEdges,
    audited: InMemoryRecordStore,
    message_type: str,
    action: str,
    fetches: int,
) -> None:
    webhook_surface.records.seed(upgraded=True)

    response = webhook_surface.post(sns.signer.message(message_type, message="subscription change"))

    assert response.status_code == 200
    assert len(sns.subscribe_requests) == fetches
    [item] = _audit_items(audited, "ref-of-pinned webhook")
    assert (item["action"], item["surface"], item["outcome"]) == (action, "webhook", "applied")
    assert WEBHOOK_ID not in repr(item)
    assert "token-1" not in repr(item)


def test_a_refused_subscription_leaves_no_audit_record(
    webhook_surface: WebhookSurface, sns: SnsEdges, audited: InMemoryRecordStore
) -> None:
    webhook_surface.records.seed(upgraded=True)

    response = webhook_surface.post(sns.signer.message("SubscriptionConfirmation", message="subscribe", topic_arn=UNLISTED_TOPIC))

    assert response.status_code == 403
    assert _audit_items(audited, "ref-of-pinned webhook") == []
