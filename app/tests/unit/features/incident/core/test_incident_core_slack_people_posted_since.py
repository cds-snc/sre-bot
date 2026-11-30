"""Unit tests for people_posted_since: whether a person posted in a Slack conversation since a time.

The reader runs over an ``AsyncMock(spec=AsyncWebClient)`` serving history pages
in order. Every page is read until a person is found, and a page that fails is
the classified result: an unread page is never "nobody posted".
"""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.slack import SlackIncidentTranscriptReader
from features.incident.core.domain import ConversationReference

pytestmark = pytest.mark.unit

_CONVERSATION = ConversationReference(system=WorkplaceSystem.SLACK, tenant="T0SLACK", vendor_id="C123")
_SINCE = datetime(2023, 11, 14, 22, 13, 20, 250000, tzinfo=UTC)
_PERSON = {"user": "U1", "text": "still looking", "ts": "3"}
_BOT = {"user": "U0BOT", "bot_id": "B9", "text": "alert", "ts": "2"}
_WEBHOOK = {"subtype": "bot_message", "text": "alert", "ts": "2"}
_JOIN = {"user": "U1", "subtype": "channel_join", "text": "joined", "ts": "1"}
_PIN = {"user": "U1", "subtype": "pinned_item", "text": "pinned", "ts": "1"}


def _page(*messages: dict[str, Any], cursor: str = "") -> dict[str, Any]:
    return {"ok": True, "messages": list(messages), "response_metadata": {"next_cursor": cursor}}


def _error(code: str) -> SlackApiError:
    return SlackApiError("boom", {"ok": False, "error": code})


async def _ask(*pages: dict[str, Any] | Exception) -> tuple[OperationResult[bool], AsyncMock]:
    client = AsyncMock(spec=AsyncWebClient)
    client.conversations_history.side_effect = list(pages)
    return await SlackIncidentTranscriptReader(client).people_posted_since(_CONVERSATION, _SINCE), client


@pytest.mark.parametrize("messages", [(), (_BOT,), (_WEBHOOK,), (_JOIN, _PIN), (_BOT, _JOIN, {"text": "no poster", "ts": "1"})])
async def test_bots_and_system_events_are_not_people(messages: tuple[dict[str, Any], ...]) -> None:
    """An empty conversation, bot posts, joins, pins and posts with no author leave the answer at no."""
    result, _ = await _ask(_page(*messages))

    assert (result.is_success, result.data) == (True, False)


@pytest.mark.parametrize("extra", [{}, {"subtype": "thread_broadcast"}, {"subtype": "file_share"}, {"subtype": "me_message"}])
async def test_a_message_from_a_person_is_activity(extra: dict[str, str]) -> None:
    """A plain message, a reply sent to the channel, a shared file and a /me message all count."""
    result, _ = await _ask(_page(_BOT, _PERSON | extra))

    assert (result.is_success, result.data) == (True, True)


async def test_a_person_on_a_later_page_is_found() -> None:
    """Bot posts filling the newest page do not hide an older person; the cursor is followed in the same window."""
    result, client = await _ask(_page(_BOT, cursor="next"), _page(_PERSON))

    assert result.data is True
    assert [call.kwargs for call in client.conversations_history.await_args_list] == [
        {"channel": "C123", "oldest": "1700000000.250000"},
        {"channel": "C123", "oldest": "1700000000.250000", "cursor": "next"},
    ]


async def test_an_empty_page_with_a_cursor_is_not_the_end() -> None:
    """Slack may answer a page with no messages; only a missing cursor ends the read."""
    result, _ = await _ask(_page(cursor="next"), _page(_PERSON))

    assert result.data is True


async def test_reading_stops_at_the_first_person_and_looks_up_nothing() -> None:
    """No later page, name or thread is read once the answer is known."""
    result, client = await _ask(_page(_PERSON | {"reply_count": 4}, cursor="next"))

    assert result.data is True
    assert client.conversations_history.await_count == 1
    for method in (client.users_info, client.users_profile_get, client.conversations_replies, client.auth_test):
        method.assert_not_called()


@pytest.mark.parametrize("pages", [(), (_page(_BOT, cursor="next"),)])
async def test_a_failed_page_is_the_classified_result_and_never_no(pages: tuple[dict[str, Any], ...]) -> None:
    """The first page or a later one: an unread page could hold a person."""
    result, _ = await _ask(*pages, _error("ratelimited"))

    assert (result.status, result.error_code, result.data) == (OperationStatus.TRANSIENT_ERROR, "ratelimited", None)


async def test_an_unclassified_error_raises() -> None:
    """A Slack code the vendor table does not name is a programming error."""
    with pytest.raises(SlackApiError):
        await _ask(_error("invalid_cursor"))


async def test_a_conversation_of_another_system_is_refused_before_any_call() -> None:
    """Slack cannot read another system's conversation."""
    client = AsyncMock(spec=AsyncWebClient)
    google = ConversationReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="spaces/1")

    result = await SlackIncidentTranscriptReader(client).people_posted_since(google, _SINCE)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.UNSUPPORTED_OPERATION)
    assert client.mock_calls == []
