"""Pins what ``/sre webhooks`` writes to its log lines: the instance by ``instance_ref``, never the URL token or URL.

Each test enters through ``/sre webhooks`` and ``slack_bolt.App.dispatch``, over the faked webhook
store and Slack edges. The token is matched as a substring of each captured line's repr, so a
field, a bound value or a URL holding it all fail the test; the URL itself is shown to the
creator and to a reveal, which the admin pins cover.
"""

from typing import Any

import pytest
from slack_sdk.errors import SlackApiError
from structlog.contextvars import merge_contextvars
from structlog.testing import capture_logs

from .conftest import CHANNEL_ID, WEBHOOK_ID, WebhookAdminSurface, click_payload, submission_payload, view_elements

pytestmark = pytest.mark.integration

INSTANCE_REF = "ref-of-pinned webhook"
OTHER_CHANNEL = "C0OTHER"


def _button(view: dict[str, Any], *, reveal: bool) -> dict[str, Any]:
    buttons = [item for item in view_elements(view) if item.get("value") == WEBHOOK_ID]
    (found,) = [item for item in buttons if (item["text"]["text"] == "Reveal") is reveal]
    return found


def _press(surface: WebhookAdminSurface, *, reveal: bool, value: str = WEBHOOK_ID) -> list[dict[str, Any]]:
    view = surface.open("webhooks list")
    button = {**_button(view, reveal=reveal), "value": value}
    with capture_logs(processors=[merge_contextvars]) as entries:
        surface.slack.interaction(click_payload(view, button))
    return entries


def _event(entries: list[dict[str, Any]], name: str) -> dict[str, Any]:
    (found,) = [entry for entry in entries if entry.get("event") == name]
    return found


def test_webhook_admin_create_logs_the_instance_never_the_token_or_url(webhook_admin_surface: WebhookAdminSurface) -> None:
    """A created webhook is logged by instance_ref, name, channel and creator; its token and URL are in no line."""
    view = webhook_admin_surface.open("webhooks create")
    (name_block,) = [block["block_id"] for block in view["blocks"] if block.get("element", {}).get("type") == "plain_text_input"]

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_admin_surface.slack.interaction(submission_payload(view, {name_block: "notify prod alerts"}))

    (token,) = webhook_admin_surface.records.ids()
    created = _event(entries, "webhook_creation_success")
    assert webhook_admin_surface.records.stored(token, "instance_ref") == {"S": created["instance_ref"]}
    assert created["name"] == "notify prod alerts"
    assert "webhook_url" not in created
    assert all(token not in repr(line) for line in entries)
    assert all("/hook/" not in repr(line) for line in entries)


@pytest.mark.parametrize(
    ("info", "join", "slack_error"),
    [
        ({"is_private": True, "is_member": False}, None, "not_in_channel"),
        (
            {"is_private": False, "is_member": False},
            SlackApiError("refused", {"ok": False, "error": "method_not_supported_for_channel_type"}),
            "method_not_supported_for_channel_type",
        ),
    ],
    ids=["private-not-member", "join-refused"],
)
def test_webhook_admin_create_refusal_logs_the_channel_and_the_slack_error(
    webhook_admin_surface: WebhookAdminSurface,
    info: dict[str, bool],
    join: SlackApiError | None,
    slack_error: str,
) -> None:
    """A refused channel is logged once as webhook_creation_channel_refused with the channel and the Slack error.

    ``conversations.info`` and ``conversations.join`` are stubbed on the fake Slack client; the
    event is asserted by name and both fields, so a dropped or renamed signal fails the test.
    """
    client = webhook_admin_surface.slack.client
    client.replies["conversations_info"] = {"ok": True, "channel": {"id": CHANNEL_ID, **info}}
    if join is not None:
        client.replies["conversations_join"] = join
    view = webhook_admin_surface.open("webhooks create")
    (name_block,) = [block["block_id"] for block in view["blocks"] if block.get("element", {}).get("type") == "plain_text_input"]

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_admin_surface.slack.interaction(submission_payload(view, {name_block: "notify prod alerts"}))

    refused = _event(entries, "webhook_creation_channel_refused")
    assert (refused["channel"], refused["slack_error"]) == (CHANNEL_ID, slack_error)
    assert refused["log_level"] == "warning"
    assert webhook_admin_surface.records.ids() == []


@pytest.mark.parametrize("reveal", [True, False], ids=["reveal", "toggle"])
def test_webhook_admin_reveal_and_toggle_log_the_instance_never_the_token(
    webhook_admin_surface: WebhookAdminSurface, reveal: bool
) -> None:
    """Reveal and toggle lines name the instance_ref read from the record and the user, never the token on the button."""
    webhook_admin_surface.records.seed(upgraded=True, channel=OTHER_CHANNEL)

    entries = _press(webhook_admin_surface, reveal=reveal)

    called = _event(entries, "reveal_webhook_called" if reveal else "toggle_webhook_called")
    assert called["instance_ref"] == INSTANCE_REF
    assert "webhook_id" not in called
    assert all(WEBHOOK_ID not in repr(line) for line in entries)


@pytest.mark.parametrize("reveal", [True, False], ids=["reveal", "toggle"])
def test_webhook_admin_press_on_a_missing_webhook_logs_no_token(webhook_admin_surface: WebhookAdminSurface, reveal: bool) -> None:
    """A button whose webhook is gone is logged as not found without the token it carried."""
    webhook_admin_surface.records.seed(upgraded=True)
    gone = "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f"

    entries = _press(webhook_admin_surface, reveal=reveal, value=gone)

    _event(entries, "reveal_webhook_not_found" if reveal else "toggle_webhook_not_found")
    assert all(gone not in repr(line) for line in entries)


@pytest.mark.parametrize("failing", ["fail_reads", "fail_writes"])
def test_webhook_admin_store_failure_lines_name_no_token(webhook_admin_surface: WebhookAdminSurface, failing: str) -> None:
    """A store read or write that fails during a toggle is logged with its error, never the token."""
    webhook_admin_surface.records.seed(upgraded=True)
    view = webhook_admin_surface.open("webhooks list")
    getattr(webhook_admin_surface.records, failing)("InternalServerError")

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_admin_surface.slack.interaction(click_payload(view, _button(view, reveal=False)))

    assert any(entry.get("event", "").startswith("webhook_") and entry.get("log_level") == "error" for entry in entries)
    assert all(WEBHOOK_ID not in repr(line) for line in entries)
