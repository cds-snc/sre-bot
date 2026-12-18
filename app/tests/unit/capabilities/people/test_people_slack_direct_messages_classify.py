"""Behaviour tests for the Slack direct-message adapter over fake asynchronous Slack Web API clients.

The fake read client answers ``users.info`` with a user object shaped like Slack's or raises a
``SlackApiError`` with a scripted code; the fake write client records ``chat.postMessage`` calls or
raises. Assertions read the reader the adapter maps and how each Slack answer is classified: a
reader gone, a fault of the bot's own token, a rate limit, or worth another try.
"""

from collections.abc import Callable
from typing import Any, cast

import pytest
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient
from slack_sdk.web.async_slack_response import AsyncSlackResponse

from capabilities.people.adapters.slack import SlackDirectMessages
from capabilities.people.domain import Delivery, DeliveryFailure, SlackReader

pytestmark = pytest.mark.unit


def _response(body: dict[str, Any]) -> AsyncSlackResponse:
    return AsyncSlackResponse(
        client=None, http_verb="POST", api_url="https://slack.com/api/x", req_args={}, data=body, headers={}, status_code=200
    )


def _refusal(code: str) -> SlackApiError:
    return SlackApiError(f"refused: {code}", _response({"ok": False, "error": code}))


class FakeClient:
    """Answers users.info with ``user`` and records chat.postMessage, unless ``error`` is set to raise."""

    def __init__(self, *, user: dict[str, Any] | None = None, error: BaseException | None = None) -> None:
        self.user = user or {}
        self.error = error
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def users_info(self, **arguments: Any) -> AsyncSlackResponse:
        self.calls.append(("users_info", arguments))
        if self.error is not None:
            raise self.error
        return _response({"ok": True, "user": self.user})

    async def chat_postMessage(self, **arguments: Any) -> AsyncSlackResponse:  # noqa: N802 - the SDK's method name
        self.calls.append(("chat_postMessage", arguments))
        if self.error is not None:
            raise self.error
        return _response({"ok": True})


def _factory(client: FakeClient) -> Callable[[], AsyncWebClient]:
    return lambda: cast(AsyncWebClient, client)


def _adapter(reads: FakeClient | None = None, writes: FakeClient | None = None) -> SlackDirectMessages:
    return SlackDirectMessages(reads=_factory(reads or FakeClient()), writes=_factory(writes or FakeClient()))


async def test_a_reader_is_read_with_its_locale_and_flags() -> None:
    reads = FakeClient(user={"id": "U1", "locale": "fr-CA", "deleted": True, "is_bot": False})

    reader = await _adapter(reads=reads).reader("U1")

    assert reader == SlackReader(user_id="U1", locale="fr-CA", deleted=True, bot=False)
    assert reads.calls == [("users_info", {"user": "U1", "include_locale": True})]


async def test_a_reader_without_a_locale_reads_none() -> None:
    reader = await _adapter(reads=FakeClient(user={"id": "U1"})).reader("U1")

    assert reader == SlackReader(user_id="U1", locale=None)


async def test_a_message_goes_to_the_user_id_without_previews() -> None:
    writes = FakeClient()

    sent = await _adapter(writes=writes).send("U1", "hello")

    assert sent is None
    assert writes.calls == [
        ("chat_postMessage", {"channel": "U1", "text": "hello", "unfurl_links": False, "unfurl_media": False})
    ]


@pytest.mark.parametrize(
    ("code", "outcome"),
    [
        ("user_not_found", Delivery.GONE),
        ("user_not_visible", Delivery.GONE),
        ("invalid_auth", Delivery.OPERATOR_FAULT),
        ("missing_scope", Delivery.OPERATOR_FAULT),
        ("ratelimited", Delivery.RATE_LIMITED),
        ("internal_error", Delivery.RETRY),
        ("a_code_slack_adds_later", Delivery.RETRY),
    ],
)
async def test_a_users_info_refusal_is_classified(code: str, outcome: Delivery) -> None:
    reader = await _adapter(reads=FakeClient(error=_refusal(code))).reader("U1")

    assert reader == DeliveryFailure(outcome, code)


@pytest.mark.parametrize(
    ("code", "outcome"),
    [
        ("channel_not_found", Delivery.GONE),
        ("is_archived", Delivery.GONE),
        ("not_in_channel", Delivery.GONE),
        ("restricted_action", Delivery.GONE),
        ("ekm_access_denied", Delivery.GONE),
        ("user_disabled", Delivery.GONE),
        ("account_inactive", Delivery.OPERATOR_FAULT),
        ("team_access_not_granted", Delivery.OPERATOR_FAULT),
        ("not_authed", Delivery.OPERATOR_FAULT),
        ("ratelimited", Delivery.RATE_LIMITED),
        ("service_unavailable", Delivery.RETRY),
        ("fatal_error", Delivery.RETRY),
    ],
)
async def test_a_post_refusal_is_classified(code: str, outcome: Delivery) -> None:
    sent = await _adapter(writes=FakeClient(error=_refusal(code))).send("U1", "hello")

    assert sent == DeliveryFailure(outcome, code)


async def test_an_unreachable_slack_is_worth_another_try() -> None:
    sent = await _adapter(writes=FakeClient(error=TimeoutError())).send("U1", "hello")

    assert sent == DeliveryFailure(Delivery.RETRY, "unreachable")
