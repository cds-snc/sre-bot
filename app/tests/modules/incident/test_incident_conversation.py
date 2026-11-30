from unittest.mock import MagicMock, patch

import pytest
from slack_sdk.errors import SlackApiError

from modules.incident import incident_conversation


def test_is_incident_channel_false():
    # Test case where the channel name does not contain 'incident'
    client = MagicMock()
    channel_id = "C123456"
    client.conversations_info.return_value = {
        "ok": True,
        "channel": {"name": "general", "is_archived": False, "is_member": False},
    }
    client.conversations_join.return_value = {"ok": True}
    assert incident_conversation.is_incident_channel(client, channel_id) == (
        False,
        False,
    )
    client.conversations_info.assert_called_once_with(channel=channel_id)
    client.conversations_join.assert_not_called()


def test_is_incident_channel_true_archived_not_member():
    # Test case where the channel name contains 'incident'
    client = MagicMock()
    channel_id = "C123456"
    client.conversations_info.return_value = {
        "ok": True,
        "channel": {"name": "incident-123", "is_archived": True, "is_member": False},
    }

    assert incident_conversation.is_incident_channel(client, channel_id) == (
        True,
        False,
    )
    client.conversations_info.assert_called_once_with(channel=channel_id)
    client.conversations_join.assert_not_called()


def test_is_incident_channel_true_not_archived_member():
    # Test case where the channel name contains 'incident'
    client = MagicMock()
    channel_id = "C123456"
    client.conversations_info.return_value = {
        "ok": True,
        "channel": {"name": "incident-123", "is_archived": False, "is_member": True},
    }

    assert incident_conversation.is_incident_channel(client, channel_id) == (
        True,
        False,
    )
    client.conversations_info.assert_called_once_with(channel=channel_id)
    client.conversations_join.assert_not_called()


@patch("modules.incident.incident_conversation.logger")
def test_is_incident_channel_raises_slack_api_error(mock_logger):
    # Test case where the Slack API call raises an exception
    client = MagicMock()
    channel_id = "C123456"

    # Test 1: Error when getting channel info
    channel_info_error = SlackApiError(
        message="channel_info_error",
        response={"ok": False, "error": "channel_info_error"},
    )
    client.conversations_info.side_effect = channel_info_error

    with pytest.raises(SlackApiError):
        incident_conversation.is_incident_channel(client, channel_id)

    client.conversations_info.assert_called_once_with(channel=channel_id)
    client.conversations_join.assert_not_called()
    mock_logger.error.assert_called_once_with(
        "incident_channel_info_error",
        channel=channel_id,
        error=str(channel_info_error),
    )

    # Reset mocks for next test
    mock_logger.reset_mock()
    client.reset_mock()

    # Test 2: Error when channel info returns not OK
    client.conversations_info.side_effect = None
    client.conversations_info.return_value = {"ok": False}

    with pytest.raises(SlackApiError):
        incident_conversation.is_incident_channel(client, channel_id)

    client.conversations_info.assert_called_once_with(channel=channel_id)
    client.conversations_join.assert_not_called()
    mock_logger.error.assert_called_once_with(
        "incident_channel_info_error",
        channel=channel_id,
        error=str(SlackApiError("Error getting the channel info", {"ok": False})),
    )

    # Reset mocks for next test
    mock_logger.reset_mock()
    client.reset_mock()

    # Test 3: Error when joining channel
    client.conversations_info.return_value = {
        "ok": True,
        "channel": {"name": "incident-123", "is_archived": False, "is_member": False},
    }
    join_channel_error = SlackApiError(
        message="join_channel_error",
        response={"ok": False, "error": "join_channel_error"},
    )
    client.conversations_join.return_value = {"ok": False}
    client.conversations_join.side_effect = join_channel_error

    with pytest.raises(SlackApiError):
        incident_conversation.is_incident_channel(client, channel_id)

    client.conversations_info.assert_called_once_with(channel=channel_id)
    client.conversations_join.assert_called_once_with(channel=channel_id)
    mock_logger.error.assert_called_once_with(
        "incident_channel_info_error",
        channel=channel_id,
        error=str(join_channel_error),
    )


def test_is_incident_channel_true_not_archived_not_member():
    # Test case where the channel name contains 'incident'
    client = MagicMock()
    channel_id = "C123456"
    client.conversations_info.return_value = {
        "ok": True,
        "channel": {"name": "incident-123", "is_archived": False, "is_member": False},
    }

    client.conversations_join.return_value = {"ok": True}
    assert incident_conversation.is_incident_channel(client, channel_id) == (
        True,
        False,
    )
    client.conversations_info.assert_called_once_with(channel=channel_id)
    client.conversations_join.assert_called_once_with(channel=channel_id)


def test_is_incident_dev_channel_true():
    # Test case where the channel name contains 'incident-dev'
    client = MagicMock()
    channel_id = "C123456"
    client.conversations_info.return_value = {
        "ok": True,
        "channel": {"name": "incident-dev-123"},
    }
    client.conversations_join.return_value = {"ok": True}

    assert incident_conversation.is_incident_channel(client, channel_id) == (
        True,
        True,
    )
    client.conversations_info.assert_called_once_with(channel=channel_id)
    client.conversations_join.assert_called_once_with(channel=channel_id)


@patch(
    "features.incident.core.adapters.google_docs.extract_google_doc_id",
    return_value="dummy_document_id",
)
@patch("modules.incident.incident_conversation.logger")
def test_get_incident_document_id_found(mock_logger, mock_extract):
    client = MagicMock()
    client.bookmarks_list.return_value = {
        "ok": True,
        "bookmarks": [
            {
                "title": "Incident report",
                "link": "https://docs.google.com/document/d/12345",
            }
        ],
    }
    document_id = incident_conversation.get_incident_document_id(client, "channel_id")
    assert document_id == "dummy_document_id"
    mock_logger.error.assert_not_called()


@patch(
    "features.incident.core.adapters.google_docs.extract_google_doc_id",
    return_value="",
)
@patch("modules.incident.incident_conversation.logger")
def test_get_incident_document_id_not_found(mock_logger, mock_extract):
    client = MagicMock()
    client.bookmarks_list.return_value = {
        "ok": True,
        "bookmarks": [
            {
                "title": "Other report",
                "link": "https://docs.google.com/document/d/67890",
            }
        ],
    }

    document_id = incident_conversation.get_incident_document_id(client, "channel_id")
    assert document_id == ""
    mock_extract.assert_not_called()
    mock_logger.error.assert_not_called()


@patch(
    "features.incident.core.adapters.google_docs.extract_google_doc_id",
    return_value="",
)
@patch("modules.incident.incident_conversation.logger")
def test_get_incident_document_id_extraction_fails(mock_logger, mock_extract):
    client = MagicMock()
    client.bookmarks_list.return_value = {
        "ok": True,
        "bookmarks": [
            {
                "title": "Incident report",
                "link": "https://docs.google.com/document/d/12345",
            }
        ],
    }

    document_id = incident_conversation.get_incident_document_id(client, "channel_id")
    assert document_id == ""
    mock_extract.assert_called_once_with("https://docs.google.com/document/d/12345")
    mock_logger.error.assert_called_once_with(
        "incident_document_bookmark_not_found",
        channel="channel_id",
        error="No bookmark link for the incident document found",
    )


@patch("modules.incident.incident_conversation.logger")
def test_get_incident_document_id_api_fails(mock_logger):
    client = MagicMock()
    client.bookmarks_list.return_value = {"ok": False}

    document_id = incident_conversation.get_incident_document_id(
        client,
        "channel_id",
    )
    assert document_id == ""
    mock_logger.error.assert_not_called()


@patch("modules.incident.incident_conversation.logger")
@patch("modules.incident.incident_conversation.log_to_sentinel")
def test_archive_channel_action_ignore(mock_log_to_sentinel, mock_logger):
    client = MagicMock()
    body = {
        "actions": [{"value": "ignore"}],
        "channel": {"id": "channel_id", "name": "incident-2024-01-12-test"},
        "message_ts": "message_ts",
        "user": {"id": "user_id"},
    }
    ack = MagicMock()
    respond = MagicMock()
    incident_conversation.archive_channel_action(client, body, ack, respond)
    ack.assert_called_once()
    client.chat_update.assert_called_once_with(
        channel="channel_id",
        text="<@user_id> has delayed scheduling and archiving this channel for 14 days.",
        ts="message_ts",
        attachments=[],
    )
    mock_log_to_sentinel.assert_called_once_with("incident_channel_archive_delayed", body)


@patch("modules.incident.incident_conversation.logger")
@patch("modules.incident.incident_conversation.schedule_retro")
@patch("modules.incident.incident_conversation.log_to_sentinel")
def test_archive_channel_action_schedule_incident(mock_log_to_sentinel, mock_schedule, mock_logger):
    client = MagicMock()

    body = {
        "actions": [{"value": "schedule_retro"}],
        "channel": {"id": "channel_id", "name": "incident-2024-01-12-test"},
        "message_ts": "message_ts",
        "user": {"id": "user_id"},
        "trigger_id": "trigger_id",
    }
    channel_info = {
        "channel_id": "channel_id",
        "channel_name": "incident-2024-01-12-test",
        "user_id": "user_id",
        "trigger_id": "trigger_id",
    }
    ack = MagicMock()
    incident_conversation.archive_channel_action(client, body, ack, MagicMock())
    assert ack.call_count == 1
    mock_schedule.open_incident_retro_modal.assert_called_once_with(client, channel_info, ack)
    mock_log_to_sentinel.assert_called_once_with("incident_retro_scheduled", body)
