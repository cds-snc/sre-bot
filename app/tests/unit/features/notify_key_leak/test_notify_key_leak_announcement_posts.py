"""Unit tests for the Slack announcement: escaped, bounded, mentioning the on-call group, classified.

A recording stand-in takes the place of the async Web client the adapter receives.
"""

import json
from typing import Any, cast

import aiohttp
import pytest
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient
from slack_sdk.web.slack_response import SlackResponse

from contracts.languages import MultilingualText
from contracts.operations import ErrorCode, OperationStatus
from contracts.workplace import WorkplaceSystem
from features.notify_key_leak.adapters.slack import SECTION_TEXT_CHARS, SlackOutcomeAnnouncer
from features.notify_key_leak.domain import Announcement, Conversation

pytestmark = pytest.mark.unit

CONVERSATION = Conversation(WorkplaceSystem.SLACK, "T1", "C1")


class _Client:
    def __init__(self, error: BaseException | None = None) -> None:
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def chat_postMessage(self, **arguments: Any) -> dict[str, Any]:  # noqa: N802 - the SDK's name
        self.calls.append(arguments)
        if self.error is not None:
            raise self.error
        return {"ok": True, "ts": "1.2"}


def _announcer(client: _Client, group: str = "S0GROUP", tenant: str = "T1") -> SlackOutcomeAnnouncer:
    return SlackOutcomeAnnouncer(cast(AsyncWebClient, client), tenant=tenant, oncall_group_id=group)


def _announcement(title: str = "Revoked", body: str = "Key k") -> Announcement:
    return Announcement(
        conversation=CONVERSATION,
        title=MultilingualText((("en-US", title), ("fr-FR", "Révoquée"))),
        body=MultilingualText((("en-US", body), ("fr-FR", "Clé k"))),
    )


def _error(code: str, headers: dict[str, str] | None = None) -> SlackApiError:
    response = SlackResponse(
        client=None,
        http_verb="POST",
        api_url="https://slack.com/api/chat.postMessage",
        req_args={},
        data={"ok": False, "error": code},
        headers=headers or {},
        status_code=200,
    )
    return SlackApiError(code, response)


async def test_each_language_is_a_section_in_order_then_the_mention() -> None:
    client = _Client()

    result = await _announcer(client).announce(_announcement())

    assert result.is_success
    (call,) = client.calls
    assert (call["channel"], call["unfurl_links"], call["unfurl_media"]) == ("C1", False, False)
    texts = [block["text"]["text"] for block in call["blocks"]]
    assert texts == ["*Revoked*\nKey k", "*Révoquée*\nClé k", "<!subteam^S0GROUP>"]
    assert all(block["text"] == {"type": "mrkdwn", "text": block["text"]["text"], "verbatim": True} for block in call["blocks"])
    assert call["text"] == "Revoked\nRévoquée"


async def test_with_no_on_call_group_nobody_is_mentioned() -> None:
    client = _Client()

    await _announcer(client, group="").announce(_announcement())

    assert "subteam" not in json.dumps(client.calls)


async def test_control_sequences_in_a_value_render_inert() -> None:
    client = _Client()

    await _announcer(client).announce(_announcement(title="<!here>", body="<!channel> <@U123> <https://x|y> & <!subteam^S1>"))

    posted = json.dumps(client.calls)
    for raw in ("<!here>", "<!channel>", "<@U123>", "<https://x", "<!subteam^S1>"):
        assert raw not in posted
    assert "&lt;!channel&gt;" in posted and "&amp;" in posted


async def test_text_past_the_limit_is_cut_after_escaping_without_splitting_an_entity() -> None:
    client = _Client()

    await _announcer(client).announce(_announcement(body="<" * 9000))

    text = client.calls[0]["blocks"][0]["text"]["text"]
    assert len(text) <= SECTION_TEXT_CHARS
    assert text.endswith("&lt;…")


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (_error("channel_not_found"), OperationStatus.NOT_FOUND, "channel_not_found"),
        (_error("invalid_auth"), OperationStatus.UNAUTHORIZED, "invalid_auth"),
        (TimeoutError(), OperationStatus.TRANSIENT_ERROR, ErrorCode.TIMEOUT),
        (aiohttp.ClientConnectionError(), OperationStatus.TRANSIENT_ERROR, ErrorCode.CONNECTION_ERROR),
    ],
)
async def test_failures_are_classified(error: BaseException, status: OperationStatus, code: str) -> None:
    result = await _announcer(_Client(error)).announce(_announcement())

    assert (result.status, result.error_code) == (status, code)


async def test_a_rate_limit_hands_back_its_retry_after() -> None:
    result = await _announcer(_Client(_error("ratelimited", {"Retry-After": "41"}))).announce(_announcement())

    assert (result.status, result.retry_after) == (OperationStatus.TRANSIENT_ERROR, 41)


async def test_a_destination_of_another_tenant_is_refused_before_any_call() -> None:
    client = _Client()

    result = await _announcer(client, tenant="T2").announce(_announcement())

    assert result.error_code == ErrorCode.TENANT_MISMATCH
    assert client.calls == []
