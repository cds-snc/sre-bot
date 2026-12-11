"""The audit records and the instance shape the legacy ``/sre webhooks`` create and toggle leave.

Each test enters through ``/sre webhooks`` and ``slack_bolt.App.dispatch`` over the harness's faked
edges: the boto3 DynamoDB client under the webhooks table, the Slack Web API, and the service scope
the legacy handlers open, whose in-memory RecordStore holds the audit trail read back here. The
record names the instance by its reference and the Slack user by their workspace and id; the URL
token never appears in it.
"""

from typing import Any

import pytest
from boto3.dynamodb.types import TypeDeserializer

from capabilities.webhooks.domain.instance_upgrade import plan_instance_upgrade
from tests.factories.incident import SLACK_TENANT

from .conftest import (
    CHANNEL_ID,
    TEAM_ID,
    USER_ID,
    WEBHOOK_ID,
    WebhookAdminSurface,
    click_payload,
    submission_payload,
    view_elements,
)

pytestmark = pytest.mark.integration

_DESERIALIZER = TypeDeserializer()


def _plain(item: dict[str, Any]) -> dict[str, Any]:
    return {name: _DESERIALIZER.deserialize(value) for name, value in item.items()}


def _create(surface: WebhookAdminSurface, name: str = "notify prod alerts") -> None:
    view = surface.open("webhooks create")
    (name_block,) = [block["block_id"] for block in view["blocks"] if block.get("element", {}).get("type") == "plain_text_input"]
    response = surface.slack.interaction(submission_payload(view, {name_block: name}))
    assert (response.status, response.body) == (200, "")


def _toggle(surface: WebhookAdminSurface) -> None:
    view = surface.open("webhooks list")
    (button,) = [item for item in view_elements(view) if item.get("value") == WEBHOOK_ID and item["text"]["text"] != "Reveal"]
    response = surface.slack.interaction(click_payload(view, button))
    assert (response.status, response.body) == (200, "")


def test_a_created_webhook_holds_the_instance_shape_the_upgrade_job_leaves_alone(
    webhook_admin_surface: WebhookAdminSurface,
) -> None:
    """The create writes the reference, the legacy tier, its channel as the destination and the version marker."""
    _create(webhook_admin_surface)

    (webhook_id,) = webhook_admin_surface.records.ids()
    stored = _plain(webhook_admin_surface.records.item(webhook_id))
    assert stored["instance_ref"] and stored["instance_ref"] != webhook_id
    assert stored["auth_tier"] == "legacy"
    assert stored["destinations"] == [{"system": "slack", "tenant": SLACK_TENANT, "conversation_id": CHANNEL_ID, "triage": True}]
    assert (stored["revision"], stored["record_version"]) == (1, 1)
    assert stored["active"] is True
    assert plan_instance_upgrade(stored, SLACK_TENANT, new_ref=lambda: "unused") is None


def test_a_create_leaves_one_applied_record_by_the_slack_user(webhook_admin_surface: WebhookAdminSurface) -> None:
    """The record names the new instance by its reference at revision 1, the actor by workspace and user id."""
    _create(webhook_admin_surface)

    (webhook_id,) = webhook_admin_surface.records.ids()
    instance_ref = _plain(webhook_admin_surface.records.item(webhook_id))["instance_ref"]
    (record,) = webhook_admin_surface.slack.audit_records(instance_ref)
    assert record["action"] == "webhooks.instance.create"
    assert record["outcome"] == "applied"
    assert record["surface"] == "chat"
    assert (record["actor_kind"], record["actor_issuer"], record["actor_subject"]) == ("user", f"slack:{TEAM_ID}", USER_ID)
    assert record["target_revision"] == 1
    assert webhook_id not in str(record)


def test_a_failed_create_leaves_one_failed_record_and_the_same_replies(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A store failure is recorded as failed with its code; the channel and the creator are told as before."""
    webhook_admin_surface.records.fail_writes("ProvisionedThroughputExceededException")

    _create(webhook_admin_surface, name="broken hook")

    (record,) = webhook_admin_surface.slack.audit_records()
    assert (record["action"], record["outcome"], record["error_code"]) == ("webhooks.instance.create", "failed", "CREATE_FAILED")
    assert "target_revision" not in record
    (announced,) = webhook_admin_surface.posts()
    assert "Something went wrong creating the webhook: broken hook" in announced["text"]


@pytest.mark.parametrize(("active", "action"), [(True, "webhooks.instance.disable"), (False, "webhooks.instance.enable")])
def test_a_toggle_leaves_one_record_with_the_revision_it_wrote(
    webhook_admin_surface: WebhookAdminSurface, active: bool, action: str
) -> None:
    """Disabling or enabling an upgraded webhook is recorded under its reference with the revision written."""
    webhook_admin_surface.records.seed(name="notify prod alerts", active=active, upgraded=True, revision=3)

    _toggle(webhook_admin_surface)

    (record,) = webhook_admin_surface.slack.audit_records("ref-of-notify prod alerts")
    assert (record["action"], record["outcome"], record["target_revision"]) == (action, "applied", 4)
    assert webhook_admin_surface.records.stored(WEBHOOK_ID, "revision") == {"N": "4"}


def test_a_toggle_that_lost_its_guard_records_nothing(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A record changed between the toggle's read and its write is kept as it is, and nothing is recorded."""
    webhook_admin_surface.records.seed(name="notify prod alerts", upgraded=True, revision=3)
    # The press reads the record twice, for its name and channel and then for the toggle's guard.
    webhook_admin_surface.records.bump_revision_after_gets(2)

    _toggle(webhook_admin_surface)

    assert webhook_admin_surface.records.is_active()
    assert webhook_admin_surface.slack.audit_records() == []
    assert webhook_admin_surface.posts() == []


def test_an_audit_store_failure_changes_no_reply(webhook_admin_surface: WebhookAdminSurface) -> None:
    """When the audit store fails, the webhook is still toggled and the channel still told."""
    webhook_admin_surface.records.seed(name="notify prod alerts", upgraded=True, revision=3)
    webhook_admin_surface.slack.fail_audit_store()

    _toggle(webhook_admin_surface)

    assert not webhook_admin_surface.records.is_active()
    (notice,) = webhook_admin_surface.posts()
    assert "notify prod alerts has been disabled" in notice["text"]


def test_a_failed_toggle_write_records_nothing(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A toggle write the store refuses changes nothing, so it leaves no record."""
    webhook_admin_surface.records.seed(name="notify prod alerts", upgraded=True, revision=3)
    webhook_admin_surface.records.fail_writes("ProvisionedThroughputExceededException")

    _toggle(webhook_admin_surface)

    assert webhook_admin_surface.slack.audit_records() == []
