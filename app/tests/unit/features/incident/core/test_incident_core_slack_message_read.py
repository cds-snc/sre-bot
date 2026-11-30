"""Unit tests for reading one Slack message for capture: read_message, read_permalink and slack_message_posted_at.

The reader runs over an ``AsyncMock(spec=AsyncWebClient)`` serving one reacted-to
message. The rendered author and text are the report's stored form, so they are
asserted literally; failures are classified results, or an exception for a Slack
code the vendor table does not name.
"""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.slack import SlackIncidentTranscriptReader, slack_message_posted_at
from features.incident.core.domain import CapturedMessage, ConversationReference, MessageReference

pytestmark = pytest.mark.unit

_CONVERSATION = ConversationReference(system=WorkplaceSystem.SLACK, tenant="T0SLACK", vendor_id="C123")
_GOOGLE = ConversationReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="spaces/1")
_TS = "1760536800.000100"
_LINK = "https://example.slack.com/archives/C123/p1760536800000100"
_PROFILES = {
    "U1": {"real_name": "Jane Doe", "display_name": "jane"},
    "U2": {"real_name": "Bob Roy", "display_name": "bob"},
}


def _client(**message: Any) -> AsyncMock:
    """Return a fake Web client whose reacted-to message is ``message`` over a plain one by U1."""
    client = AsyncMock(spec=AsyncWebClient)
    raw = {"type": "message", "ts": _TS, "user": "U1", "text": "rolled back"} | message
    client.reactions_get.return_value = {"ok": True, "type": "message", "message": raw}
    client.chat_getPermalink.return_value = {"ok": True, "permalink": _LINK}
    client.users_profile_get.side_effect = lambda user: {"ok": True, "profile": _PROFILES[user]}
    return client


def _error(code: str) -> SlackApiError:
    return SlackApiError("boom", {"ok": False, "error": code})


async def _text(client: AsyncMock) -> str:
    result = await SlackIncidentTranscriptReader(client).read_message(_CONVERSATION, _TS)
    assert result.is_success and result.data is not None
    return result.data.text


async def test_a_message_is_read_with_its_author_time_and_link() -> None:
    """The profile's full name, the ts as a UTC time, and a reference naming the message and its link."""
    client = _client()

    result = await SlackIncidentTranscriptReader(client).read_message(_CONVERSATION, _TS)

    assert result.data == CapturedMessage(
        author="Jane Doe",
        text="rolled back",
        posted_at=datetime(2025, 10, 15, 14, 0, 0, 100, tzinfo=UTC),
        reference=MessageReference(
            system=WorkplaceSystem.SLACK, tenant="T0SLACK", conversation_id="C123", message_id=_TS, url=_LINK
        ),
    )
    client.reactions_get.assert_awaited_once_with(channel="C123", timestamp=_TS)
    client.chat_getPermalink.assert_awaited_once_with(channel="C123", message_ts=_TS)


async def test_a_thread_reply_is_read_itself_and_never_through_its_parent() -> None:
    """Only the exact message is asked for; no history or replies read can answer the parent instead."""
    client = _client(thread_ts="1760530000.000001", text="the reply")

    assert await _text(client) == "the reply"

    client.conversations_history.assert_not_called()
    client.conversations_replies.assert_not_called()


async def test_forwarded_messages_are_appended_without_code_fences() -> None:
    """Each attachment's fallback follows the text on its own line; one without a fallback adds nothing."""
    client = _client(text="see", attachments=[{"fallback": "```disk full```"}, {"title": "no fallback"}, {"fallback": "again"}])

    assert await _text(client) == "see\nForwarded Message: disk full\nForwarded Message: again"


@pytest.mark.parametrize(("text", "expected"), [("graph", "graph\nImage: https://f/1"), ("", "Image: https://f/1")])
async def test_the_first_file_is_appended_as_an_image_link(text: str, expected: str) -> None:
    """Only the first file is kept, on its own line when there is text before it."""
    client = _client(text=text, files=[{"url_private": "https://f/1"}, {"url_private": "https://f/2"}])

    assert await _text(client) == expected


@pytest.mark.parametrize("files", [[], [{"mode": "tombstone"}]])
async def test_a_file_with_nothing_to_link_adds_nothing(files: list[dict[str, Any]]) -> None:
    """A deleted file has no link, so the text stays as it is."""
    assert await _text(_client(files=files)) == "rolled back"


async def test_mentions_become_display_names_each_looked_up_once() -> None:
    """Every mention, forwarded ones included, is replaced by the handle; the author's profile is not read twice."""
    client = _client(text="<@U2> and <@U1>, thanks <@U2>", attachments=[{"fallback": "from <@U2>"}])

    assert await _text(client) == "@bob and @jane, thanks @bob\nForwarded Message: from @bob"

    assert sorted(call.kwargs["user"] for call in client.users_profile_get.await_args_list) == ["U1", "U2"]


async def test_a_bot_post_without_a_user_is_named_from_its_bot_fields() -> None:
    """An alerting post has no profile to read; it is named as the transcript names it."""
    client = _client(user=None, bot_id="B9", username="Alertmanager")

    result = await SlackIncidentTranscriptReader(client).read_message(_CONVERSATION, _TS)

    assert result.data is not None
    assert result.data.author == "Alertmanager"
    client.users_profile_get.assert_not_called()


async def test_an_author_without_a_full_name_is_named_by_id() -> None:
    """A profile without a real name still attributes the message."""
    client = _client()
    client.users_profile_get.side_effect = lambda user: {"ok": True, "profile": {}}

    result = await SlackIncidentTranscriptReader(client).read_message(_CONVERSATION, _TS)

    assert result.data is not None
    assert result.data.author == "U1"


async def test_reading_does_not_change_the_payload_slack_returned() -> None:
    """The rendering works on its own values."""
    client = _client(text="see", attachments=[{"fallback": "```x```"}], files=[{"url_private": "https://f/1"}])

    await _text(client)

    raw = client.reactions_get.return_value["message"]
    assert (raw["text"], raw["attachments"]) == ("see", [{"fallback": "```x```"}])


@pytest.mark.parametrize(
    "response",
    [
        {"ok": True, "type": "file", "file": {"id": "F1"}},
        {"ok": True, "type": "message"},
        {"ok": True, "type": "message", "message": {"ts": "1760536800.000999", "user": "U1", "text": "another"}},
    ],
)
async def test_an_answer_that_is_not_the_message_is_not_found(response: dict[str, Any]) -> None:
    """Another message, a file or nothing is never captured in the message's place."""
    client = _client()
    client.reactions_get.return_value = response

    result = await SlackIncidentTranscriptReader(client).read_message(_CONVERSATION, _TS)

    assert (result.status, result.error_code) == (OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND)


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("message_not_found", OperationStatus.NOT_FOUND),
        ("missing_scope", OperationStatus.UNAUTHORIZED),
        ("ratelimited", OperationStatus.TRANSIENT_ERROR),
    ],
)
@pytest.mark.parametrize("method", ["reactions_get", "chat_getPermalink", "users_profile_get"])
async def test_a_failed_call_is_the_classified_result(method: str, code: str, status: OperationStatus) -> None:
    """Any of the calls failing fails the read: a capture without its link or author is never half-made."""
    client = _client()
    getattr(client, method).side_effect = _error(code)

    result = await SlackIncidentTranscriptReader(client).read_message(_CONVERSATION, _TS)

    assert (result.status, result.error_code) == (status, code)


@pytest.mark.parametrize("method", ["reactions_get", "chat_getPermalink", "users_profile_get"])
async def test_an_unclassified_error_raises(method: str) -> None:
    """A Slack code the vendor table does not name is a programming error."""
    client = _client()
    getattr(client, method).side_effect = _error("bad_timestamp")

    with pytest.raises(SlackApiError):
        await SlackIncidentTranscriptReader(client).read_message(_CONVERSATION, _TS)


@pytest.mark.parametrize("answer", [{"ok": True}, {"ok": True, "permalink": ""}])
async def test_no_permalink_in_the_answer_is_an_invalid_response(answer: dict[str, Any]) -> None:
    """The report identifies a message by its link, so a read or a removal cannot go on without one."""
    client = _client()
    client.chat_getPermalink.return_value = answer
    reader = SlackIncidentTranscriptReader(client)

    for result in (await reader.read_message(_CONVERSATION, _TS), await reader.read_permalink(_CONVERSATION, _TS)):
        assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_RESPONSE)


async def test_the_permalink_is_read_without_reading_the_message() -> None:
    """A removal needs only the link: a deleted message cannot be read."""
    client = _client()

    result = await SlackIncidentTranscriptReader(client).read_permalink(_CONVERSATION, _TS)

    assert (result.is_success, result.data) == (True, _LINK)
    client.reactions_get.assert_not_called()


async def test_a_failed_permalink_read_is_the_classified_result() -> None:
    """A classified Slack error comes back as its result."""
    client = _client()
    client.chat_getPermalink.side_effect = _error("message_not_found")

    result = await SlackIncidentTranscriptReader(client).read_permalink(_CONVERSATION, _TS)

    assert (result.status, result.error_code) == (OperationStatus.NOT_FOUND, "message_not_found")


async def test_a_conversation_of_another_system_is_refused_before_any_call() -> None:
    """Slack cannot read another system's message."""
    client = _client()
    reader = SlackIncidentTranscriptReader(client)

    for result in (await reader.read_message(_GOOGLE, _TS), await reader.read_permalink(_GOOGLE, _TS)):
        assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.UNSUPPORTED_OPERATION)
    assert client.mock_calls == []


def test_the_posted_time_of_a_message_id_keeps_its_microseconds() -> None:
    """A removal derives the same time, so the same key, that the capture read."""
    assert slack_message_posted_at(_TS) == datetime(2025, 10, 15, 14, 0, 0, 100, tzinfo=UTC)


@pytest.mark.parametrize("message_id", ["", "not-a-ts"])
def test_a_malformed_message_id_has_no_posted_time(message_id: str) -> None:
    """No key can be derived from an id that is not a Slack ts."""
    assert slack_message_posted_at(message_id) is None


def test_a_captured_message_with_a_naive_time_is_refused() -> None:
    """Its time becomes the timeline key, so it must name an instant."""
    reference = MessageReference(system=WorkplaceSystem.SLACK, tenant="T0SLACK", conversation_id="C123", message_id=_TS)

    with pytest.raises(ValueError, match="posted_at"):
        CapturedMessage(author="Jane Doe", text="rolled back", posted_at=datetime(2025, 10, 15, 14, 0), reference=reference)
