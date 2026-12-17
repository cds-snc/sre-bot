"""Unit tests for the on-call Slack poster: how a channel post, a direct message and a locale read answer.

A fake Web API client records each call and answers from what the test configured: the channel's
``conversations.info``, or a Slack error raised by a method. The poster receives it through its
constructor, as it receives the real ``AsyncWebClient``. Assertions are on the calls made and on the
result's status and error code, which decide whether the handover post is retried or the admins told.
"""

from typing import Any, cast

import pytest
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient
from slack_sdk.web.slack_response import SlackResponse

from capabilities.oncall.adapters.slack import SlackConversationPoster
from contracts.operations import ErrorCode, OperationStatus

pytestmark = pytest.mark.unit

CHANNEL = "C0WEBSITE1"


def _error(code: str) -> SlackApiError:
    response = SlackResponse(
        client=None,
        http_verb="POST",
        api_url="https://slack.com/api/x",
        req_args={},
        data={"ok": False, "error": code},
        headers={},
        status_code=200,
    )
    return SlackApiError(code, response)


class Client:
    def __init__(self, channel: dict[str, Any] | None = None, **errors: BaseException) -> None:
        self.channel = channel or {"is_member": True}
        self.errors = errors
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def _answer(self, method: str, kwargs: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((method, kwargs))
        if method in self.errors:
            raise self.errors[method]
        return data

    async def conversations_info(self, **kwargs: Any) -> dict[str, Any]:
        return await self._answer("conversations_info", kwargs, {"ok": True, "channel": self.channel})

    async def conversations_join(self, **kwargs: Any) -> dict[str, Any]:
        return await self._answer("conversations_join", kwargs, {"ok": True})

    async def chat_postMessage(self, **kwargs: Any) -> dict[str, Any]:
        return await self._answer("chat_postMessage", kwargs, {"ok": True})

    async def users_info(self, **kwargs: Any) -> dict[str, Any]:
        return await self._answer("users_info", kwargs, {"ok": True, "user": {"locale": "fr-CA"}})


def _poster(client: Client) -> SlackConversationPoster:
    web = cast(AsyncWebClient, client)
    return SlackConversationPoster(reads=web, writes=web)


async def test_a_public_channel_the_bot_is_not_in_is_joined_then_posted_without_previews() -> None:
    client = Client({"is_member": False, "is_private": False})

    result = await _poster(client).post(CHANNEL, "hello")

    assert result.is_success
    assert [method for method, _ in client.calls] == ["conversations_info", "conversations_join", "chat_postMessage"]
    assert client.calls[-1][1] == {"channel": CHANNEL, "text": "hello", "unfurl_links": False, "unfurl_media": False}


@pytest.mark.parametrize(
    ("client", "posted"),
    [
        (Client({"is_member": False, "is_private": True}), False),
        (Client({"is_member": True, "is_archived": True}), False),
        (Client(conversations_info=_error("channel_not_found")), False),
        (
            Client({"is_member": False, "is_private": False}, conversations_join=_error("method_not_supported_for_channel_type")),
            False,
        ),
        (Client(chat_postMessage=_error("not_in_channel")), True),
    ],
    ids=["private-without-the-bot", "archived", "unknown", "unjoinable", "removed-meanwhile"],
)
async def test_a_channel_that_cannot_take_the_post_is_not_writable(client: Client, posted: bool) -> None:
    result = await _poster(client).post(CHANNEL, "hello")

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.CONVERSATION_NOT_WRITABLE)
    assert ("chat_postMessage" in [method for method, _ in client.calls]) is posted


async def test_a_rate_limit_is_rate_limited_and_a_timeout_is_an_unknown_outcome() -> None:
    limited = await _poster(Client(chat_postMessage=_error("ratelimited"))).post(CHANNEL, "hello")
    timed_out = await _poster(Client(chat_postMessage=TimeoutError())).post(CHANNEL, "hello")

    assert (limited.status, limited.error_code) == (OperationStatus.TRANSIENT_ERROR, ErrorCode.RATE_LIMITED)
    assert (timed_out.status, timed_out.error_code) == (OperationStatus.TRANSIENT_ERROR, None)


async def test_a_direct_message_goes_to_the_user_and_the_locale_is_read_from_users_info() -> None:
    client = Client()
    poster = _poster(client)

    sent = await poster.direct_message("UCAROL", "hi")
    locale = await poster.user_locale("UCAROL")

    assert sent.is_success and locale.data == "fr-CA"
    assert client.calls[0] == (
        "chat_postMessage",
        {"channel": "UCAROL", "text": "hi", "unfurl_links": False, "unfurl_media": False},
    )
    assert client.calls[1] == ("users_info", {"user": "UCAROL", "include_locale": True})


async def test_an_unknown_slack_code_is_a_result_for_a_direct_message_and_raised_for_a_channel_post() -> None:
    """A direct message and a locale read follow a saved swap, so a code Slack's classification table does not
    name answers a permanent error the swap can report as missed; a channel post lets it reach the job's
    error boundary, which logs it with its traceback."""
    unknown = _error("an_unlisted_code")
    poster = _poster(Client(chat_postMessage=unknown, users_info=unknown))

    sent = await poster.direct_message("UCAROL", "hello")
    locale = await poster.user_locale("UCAROL")

    assert (sent.status, sent.error_code) == (OperationStatus.PERMANENT_ERROR, "an_unlisted_code")
    assert (locale.status, locale.error_code) == (OperationStatus.PERMANENT_ERROR, "an_unlisted_code")
    with pytest.raises(SlackApiError):
        await poster.post(CHANNEL, "hello")
