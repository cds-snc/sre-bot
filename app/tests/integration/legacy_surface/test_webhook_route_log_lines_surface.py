"""Pins what ``POST /hook/{webhook_id}`` writes to its log lines and to Sentinel, through the production ASGI app.

The URL ``webhook_id`` is the legacy credential, so it never appears in a log line or a
Sentinel event; the instance is named by ``instance_ref``, bound for every line of the
request once the record is read. Log lines are captured with structlog's contextvars merged,
as the production pipeline merges them, so a value bound for the request is seen on every
line. The webhook store, the Slack Web API, Sentinel and the SNS certificate and subscribe
endpoints are faked at their external edges.
"""

from collections.abc import Callable
from typing import Any

import pytest
from structlog.contextvars import merge_contextvars
from structlog.testing import capture_logs

from tests.integration.legacy_surface.conftest import (
    SNS_TOPIC_ARN,
    WEBHOOK_CHANNEL,
    WEBHOOK_ID,
    WEBHOOK_SENDER_IP,
    SnsEdges,
    WebhookSurface,
)

pytestmark = pytest.mark.integration

UNKNOWN_ID = "9f8e7d6c-5b4a-4392-8170-6f5e4d3c2b1a"
INSTANCE_REF = "ref-of-pinned webhook"
TEXT_PAYLOAD = {"text": "disk usage at 91 percent on the batch host"}
UNLISTED_TOPIC = SNS_TOPIC_ARN.replace(SNS_TOPIC_ARN.split(":")[4], "2" * 12)


def _invocation(entries: list[dict[str, Any]]) -> dict[str, Any]:
    (event,) = [entry for entry in entries if entry.get("event") == "webhook_invocation"]
    return event


def _unknown(surface: WebhookSurface, sns: SnsEdges) -> tuple[str, int]:
    surface.records.seed(upgraded=True)
    return UNKNOWN_ID, surface.post(TEXT_PAYLOAD, webhook_id=UNKNOWN_ID).status_code


def _inactive(surface: WebhookSurface, sns: SnsEdges) -> tuple[str, int]:
    surface.records.seed(upgraded=True, active=False)
    return WEBHOOK_ID, surface.post(TEXT_PAYLOAD).status_code


def _store_down(surface: WebhookSurface, sns: SnsEdges) -> tuple[str, int]:
    surface.records.seed(upgraded=True)
    surface.records.fail_reads("ValidationException")
    return WEBHOOK_ID, surface.post(TEXT_PAYLOAD).status_code


def _invalid_body(surface: WebhookSurface, sns: SnsEdges) -> tuple[str, int]:
    surface.records.seed(upgraded=True)
    return WEBHOOK_ID, surface.post("{not json").status_code


def _refused(surface: WebhookSurface, sns: SnsEdges) -> tuple[str, int]:
    surface.records.seed(upgraded=True)
    message = sns.signer.message("SubscriptionConfirmation", message="subscribe", topic_arn=UNLISTED_TOPIC)
    return WEBHOOK_ID, surface.post(message).status_code


def _delivered(surface: WebhookSurface, sns: SnsEdges) -> tuple[str, int]:
    surface.records.seed(upgraded=True)
    return WEBHOOK_ID, surface.post(TEXT_PAYLOAD).status_code


def _post_failed(surface: WebhookSurface, sns: SnsEdges) -> tuple[str, int]:
    surface.records.seed(upgraded=True)
    surface.slack.replies["chat_postMessage"] = RuntimeError("slack is down")
    return WEBHOOK_ID, surface.post(TEXT_PAYLOAD).status_code


@pytest.mark.parametrize(
    ("outcome", "status"),
    [
        (_unknown, 404),
        (_inactive, 404),
        (_store_down, 503),
        (_invalid_body, 400),
        (_refused, 403),
        (_delivered, 200),
        (_post_failed, 500),
    ],
    ids=["unknown", "inactive", "store-down", "invalid-body", "refused", "delivered", "post-failed"],
)
def test_webhook_route_no_log_line_or_sentinel_event_names_the_url_token(
    webhook_surface: WebhookSurface,
    sns: SnsEdges,
    outcome: Callable[[WebhookSurface, SnsEdges], tuple[str, int]],
    status: int,
) -> None:
    """Whatever the outcome, the token the sender used is in no captured line and no Sentinel event.

    The token is matched as a substring of each line's repr, so a field, a bound value or a
    URL path holding it all fail the test.
    """
    with capture_logs(processors=[merge_contextvars]) as entries:
        token, answered = outcome(webhook_surface, sns)

    assert answered == status
    assert entries
    assert all(token not in repr(line) for line in entries)
    assert all(token not in repr(event) for event in webhook_surface.sentinel_events)


@pytest.mark.parametrize(("prefix", "mount"), [("/hook", "bare"), ("/api/v1/hook", "api_v1")])
def test_webhook_route_invocation_names_the_instance_its_name_channel_and_mount(
    webhook_surface: WebhookSurface, prefix: str, mount: str
) -> None:
    """A known instance's ``webhook_invocation`` names its instance_ref, name, channel and the mount the sender used."""
    webhook_surface.records.seed(upgraded=True, hook_type="info")

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_surface.post(TEXT_PAYLOAD, prefix=prefix, headers={"user-agent": "fingerprint-agent/1.0"})

    event = _invocation(entries)
    assert "webhook_id" not in event
    assert event["instance_ref"] == INSTANCE_REF
    assert (event["webhook_name"], event["channel"], event["mount"]) == ("pinned webhook", WEBHOOK_CHANNEL, mount)
    assert (event["ip_address"], event["user_agent"]) == (WEBHOOK_SENDER_IP, "fingerprint-agent/1.0")


def test_webhook_route_invocation_for_an_unknown_token_names_no_instance(webhook_surface: WebhookSurface) -> None:
    """An unknown token's ``webhook_invocation`` has a null instance_ref and no name or channel, only who sent it and where."""
    webhook_surface.records.seed(upgraded=True)

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_surface.post(TEXT_PAYLOAD, webhook_id=UNKNOWN_ID)

    event = _invocation(entries)
    assert event["instance_ref"] is None
    assert "webhook_name" not in event
    assert "channel" not in event
    assert (event["mount"], event["ip_address"]) == ("bare", WEBHOOK_SENDER_IP)


def test_webhook_route_lines_from_the_legacy_modules_carry_the_instance_ref(webhook_surface: WebhookSurface) -> None:
    """A line written deep in the legacy pipeline (an email the Slack lookup cannot resolve) carries the request's instance_ref.

    The lookup failure is raised at the Slack edge; the line is written by the users helper,
    which knows nothing of the instance, so the value can only come from the request binding.
    """
    webhook_surface.records.seed(upgraded=True, hook_type="info")
    webhook_surface.slack.replies["users_lookupByEmail"] = RuntimeError("users_not_found")

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_surface.post({"text": "paging someone@example.com"})

    (failed,) = [entry for entry in entries if entry.get("event") == "replace_users_emails_with_mention_failed"]
    assert failed["instance_ref"] == INSTANCE_REF
    assert failed["mount"] == "bare"


def test_webhook_route_binding_ends_with_the_request(webhook_surface: WebhookSurface) -> None:
    """A request for an unknown token after a delivered one carries no instance_ref from the earlier request."""
    webhook_surface.records.seed(upgraded=True, hook_type="info")
    webhook_surface.post(TEXT_PAYLOAD)

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_surface.post(TEXT_PAYLOAD, webhook_id=UNKNOWN_ID)

    assert all(INSTANCE_REF not in repr(line) for line in entries)


def test_webhook_route_invalid_body_logs_its_length_never_its_content(webhook_surface: WebhookSurface) -> None:
    """A body that is not JSON is answered 400 and logged by its length and the parser's error, never its text."""
    webhook_surface.records.seed(upgraded=True)
    body = "{not json but holds a secret-looking value"

    with capture_logs(processors=[merge_contextvars]) as entries:
        response = webhook_surface.post(body)

    assert response.status_code == 400
    (error,) = [entry for entry in entries if entry.get("event") == "payload_validation_error"]
    assert error["body_length"] == len(body)
    assert "payload" not in error
    assert all("secret-looking" not in repr(line) for line in entries)


def test_webhook_route_sentinel_line_names_the_source_address(webhook_surface: WebhookSurface) -> None:
    """The ``webhook_sent`` line names the instance, the channel and the sender's address, as the audit table's source address."""
    webhook_surface.records.seed(upgraded=True)

    with capture_logs() as entries:
        webhook_surface.post(TEXT_PAYLOAD)

    (line,) = [entry for entry in entries if "sentinel_message" in entry]
    assert line["sentinel_message"] == {
        "instance_ref": INSTANCE_REF,
        "channel": WEBHOOK_CHANNEL,
        "source_address": WEBHOOK_SENDER_IP,
    }


def test_webhook_route_classic_sentinel_event_keeps_the_record_without_its_id(webhook_surface: WebhookSurface) -> None:
    """The classic event keeps the stored record and the posted payload its alert rules read, without the token.

    The record copy loses its ``id``; the posted payload's incident "ignore" button, whose value
    is the token, carries the redaction mask in the copy only, while the message posted to Slack
    keeps it.
    """
    webhook_surface.records.seed(upgraded=True, hook_type="alert")

    webhook_surface.post(TEXT_PAYLOAD)

    (classic,) = webhook_surface.sentinel_events
    assert set(classic["message"]) == {"webhook", "payload"}
    assert "id" not in classic["message"]["webhook"]
    assert classic["message"]["webhook"]["name"] == {"S": "pinned webhook"}
    payload = classic["message"]["payload"]
    assert payload["channel"] == WEBHOOK_CHANNEL
    actions = {action["name"]: action for action in payload["attachments"][-1]["actions"]}
    assert actions["ignore-incident"]["value"] == "***REDACTED***"
    assert actions["call-incident"]["value"] == TEXT_PAYLOAD["text"]
    (posted,) = webhook_surface.webhook_posts
    assert WEBHOOK_ID in repr(posted["attachments"])


def test_webhook_route_classic_sentinel_event_masks_a_token_the_sender_put_in_its_payload(
    webhook_surface: WebhookSurface,
) -> None:
    """A sender that puts its own URL in the payload has it masked in the classic copy, at any depth, and posted unchanged.

    The token appears in the text and inside a block's text object, the places a sender's
    message carries free text; the classic copy holds the redaction mask in both.
    """
    webhook_surface.records.seed(upgraded=True, hook_type="info")
    url = f"https://bot.example/hook/{WEBHOOK_ID}"
    body = {
        "text": f"posted through {url}",
        "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": f"sender {WEBHOOK_ID}"}}],
    }

    response = webhook_surface.post(body)

    assert response.status_code == 200
    (classic,) = webhook_surface.sentinel_events
    assert WEBHOOK_ID not in repr(classic)
    payload = classic["message"]["payload"]
    assert payload["text"] == "posted through https://bot.example/hook/***REDACTED***"
    assert payload["blocks"][0]["text"]["text"] == "sender ***REDACTED***"
    (posted,) = webhook_surface.webhook_posts
    assert posted["text"] == body["text"]


def test_webhook_route_legacy_call_line_names_the_route_and_query_keys(webhook_surface: WebhookSurface) -> None:
    """The legacy-endpoint line on the bare mount names the matched route template and the query keys, never the path or a value.

    The route template is FastAPI's own (the OpenTelemetry ``http.route`` value), so the line
    needs no list of credential-bearing paths.
    """
    webhook_surface.records.seed(upgraded=True, hook_type="info")

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_surface.client.post(f"/hook/{WEBHOOK_ID}?source=alarm&ref=r-1", json=TEXT_PAYLOAD)

    (line,) = [entry for entry in entries if entry.get("event") == "legacy_api_endpoint_accessed"]
    assert line["route"] == "/hook/{webhook_id}"
    assert line["query_keys"] == ["ref", "source"]
    assert "path" not in line
    assert "query_params" not in line
    assert "r-1" not in repr(line)
    assert WEBHOOK_ID not in repr(line)


def test_webhook_route_legacy_call_line_logs_the_referrer_origin_only(webhook_surface: WebhookSurface) -> None:
    """A ``Referer`` holding a webhook URL is logged as its scheme and host, never its path, query or credentials."""
    webhook_surface.records.seed(upgraded=True, hook_type="info")
    referer = f"https://user:pw@tools.example:8443/hook/{WEBHOOK_ID}?k=v"

    with capture_logs(processors=[merge_contextvars]) as entries:
        webhook_surface.post(TEXT_PAYLOAD, headers={"referer": referer})

    (line,) = [entry for entry in entries if entry.get("event") == "legacy_api_endpoint_accessed"]
    assert line["referer_origin"] == "https://tools.example:8443"
    assert "referer" not in line
    assert all(WEBHOOK_ID not in repr(entry) for entry in entries)
    assert all("pw@" not in repr(entry) for entry in entries)
