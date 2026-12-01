from unittest.mock import ANY, MagicMock, call, patch

import pytest

from modules import incident_helper

# Legacy command tests to be removed once transition period is over


@patch("modules.incident.incident_helper.incident_drive.create_folder")
def test_legacy_handle_incident_command_with_create_command(mock_create_folder):
    mock_create_folder.return_value = {"id": "test_id", "name": "foo bar"}
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_incident_command(["create-folder", "foo", "bar"], MagicMock(), MagicMock(), respond, ack)
    mock_create_folder.assert_called_once_with("foo bar", ANY)

    respond.assert_has_calls(
        [
            call(
                "The `/sre incident create-folder` command is deprecated and will be discontinued after 2025-11-01. Please use `/sre incident create folder <folder_name>` instead."
            ),
            call("Product `foo bar` created."),
        ]
    )


@patch("modules.incident.incident_helper.incident_drive.create_folder")
def test_legacy_handle_incident_command_with_create_command_error(mock_create_folder):
    mock_create_folder.return_value = None
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_incident_command(["create-folder", "foo", "bar"], MagicMock(), MagicMock(), respond, ack)
    respond.assert_has_calls(
        [
            call(
                "The `/sre incident create-folder` command is deprecated and will be discontinued after 2025-11-01. Please use `/sre incident create folder <folder_name>` instead."
            ),
            call("Failed to create product `foo bar`."),
        ]
    )


@patch("modules.incident.incident_helper.incident_folder.list_folders_view")
def test_legacy_handle_incident_command_with_list_folders(mock_list_folders):
    client = MagicMock()
    body = MagicMock()
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_incident_command(["list-folders"], client, body, respond, ack)
    mock_list_folders.assert_called_once_with(client, body, ack)


# New command tests


def test_handle_incident_command_with_empty_args():
    client = MagicMock()
    respond = MagicMock()
    ack = MagicMock()
    body = MagicMock()
    incident_helper.handle_incident_command([], client, body, respond, ack)
    respond.assert_called_once_with("Please provide a valid command. Type `/sre incident help` to see a list of commands.")


def test_handle_incident_command_with_unknown_command():
    respond = MagicMock()
    ack = MagicMock()
    incident_helper.handle_incident_command(["foo"], MagicMock(), MagicMock(), respond, ack)
    respond.assert_called_once_with("Unknown command: foo. Type `/sre incident help` to see a list of commands.")


@pytest.mark.parametrize("command", ["summary", "add_summary"])
def test_handle_incident_command_treats_removed_summary_commands_as_unknown(command):
    """summary and add_summary are no longer handled: the only reply is the unknown-command text.

    The client is a mock so any modal or channel post would be recorded; none happens.
    """
    client = MagicMock()
    respond = MagicMock()
    ack = MagicMock()
    incident_helper.handle_incident_command([command], client, {"channel_id": "channel_id"}, respond, ack)
    respond.assert_called_once_with(f"Unknown command: {command}. Type `/sre incident help` to see a list of commands.")
    client.views_open.assert_not_called()
    client.chat_postMessage.assert_not_called()


def test_handle_incident_command_dispatches_to_correct_handler():
    client = MagicMock()
    body = MagicMock()
    respond = MagicMock()
    ack = MagicMock()

    handler_map = {}
    handler_map.update(incident_helper.get_resource_handlers())
    handler_map.update(incident_helper.get_incident_actions())

    for first_arg, handler in handler_map.items():
        handler_name = handler.__name__
        with patch(f"modules.incident.incident_helper.{handler_name}") as handler_mock:
            args = [first_arg, "dummy_action"]
            incident_helper.handle_incident_command(args, client, body, respond, ack)
            assert handler_mock.called, f"{handler_name} should be called for first_arg '{first_arg}'"


# Incident level actions


def test_handle_help():
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_incident_command(["help"], MagicMock(), MagicMock(), respond, ack)
    respond.assert_called_once_with(incident_helper.help_text)


def test_handle_help_with_french():
    respond = MagicMock()
    ack = MagicMock()
    client = MagicMock()
    body = MagicMock()

    incident_helper.handle_help(client, body, respond, ack, ["fr"], {})
    respond.assert_called_once_with(incident_helper.help_text_fr)


@patch("modules.incident.incident_helper.schedule_retro")
def test_handle_schedule_with_no_option(mock_schedule_retro):
    client = MagicMock()
    body = {
        "channel_id": "channel_id",
        "channel_name": "incident-2024-01-12-test",
        "user_id": "user_id",
    }
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_schedule(client, body, respond, ack, [], {})
    mock_schedule_retro.open_incident_retro_modal.assert_called_once_with(client, body, ack)


def test_handle_schedule_with_invalid_option():
    respond = MagicMock()
    ack = MagicMock()
    client = MagicMock()
    body = MagicMock()
    schedule_help_text = """`/sre incident schedule [options]`

*Options:*
• `retro` — schedule a retrospective for the incident

Use `/sre incident help` to see a list of commands."""
    incident_helper.handle_schedule(client, body, respond, ack, ["asdf"], {})
    respond.assert_called_once_with(schedule_help_text)


@patch("modules.incident.incident_helper.schedule_retro")
def test_handle_schedule_with_retro(mock_schedule_retro):
    client = MagicMock()
    body = {
        "channel_id": "channel_id",
        "channel_name": "incident-2024-01-12-test",
        "user_id": "user_id",
    }
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_schedule(client, body, respond, ack, ["retro"], {})
    mock_schedule_retro.open_incident_retro_modal.assert_called_once_with(client, body, ack)


@patch("modules.incident.incident_helper.schedule_retro")
def test_handle_incident_command_with_schedule(mock_schedule_retro):
    client = MagicMock()
    body = {
        "channel_id": "channel_id",
        "channel_name": "incident-2024-01-12-test",
        "user_id": "user_id",
    }
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_incident_command(["schedule", "retro"], client, body, respond, ack)
    mock_schedule_retro.open_incident_retro_modal.assert_called_once_with(client, body, ack)


# resource level actions


def test_handle_channels_with_no_action():
    respond = MagicMock()
    ack = MagicMock()
    client = MagicMock()
    body = MagicMock()
    channels_help_text = """`/sre incident channels <action> [options] [arguments]`

*Actions:*
• `<Upcoming feature>` — manage incident channels"""
    incident_helper.handle_channels(client, body, respond, ack, None, [], {})
    respond.assert_called_once_with(channels_help_text)


def test_handle_products_with_no_action():
    respond = MagicMock()
    ack = MagicMock()
    product_help_text = """`/sre incident products <action> [options] [arguments]`

*Actions:*
• `create <product_name>` — create a new product name to be referenced in the incident resources
  _Tip: Use quotes for multi-word product names: `create "product name"`_
• `list` — list all products currently available in the incident resources

Use `/sre incident help` to see a list of commands."""
    incident_helper.handle_products(MagicMock(), MagicMock(), respond, ack, None, [], {})
    respond.assert_called_once_with(product_help_text)


@patch("modules.incident.incident_helper.incident_drive.create_folder")
def test_handle_products_with_create(mock_create_folder):
    mock_create_folder.return_value = {"id": "test_id", "name": "foo bar"}
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_products(MagicMock(), MagicMock(), respond, ack, "create", ["foo", "bar"], {})
    mock_create_folder.assert_called_once_with("foo bar", ANY)

    respond.assert_called_once_with("Product `foo bar` created.")


@patch("modules.incident.incident_helper.incident_drive.create_folder")
def test_handle_products_create_without_name(mock_create_folder):
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_products(MagicMock(), MagicMock(), respond, ack, "create", [], {})

    respond.assert_called_once_with("Please provide a product name using `create <product_name>`")


@patch("modules.incident.incident_helper.incident_drive.create_folder")
def test_handle_products_with_create_error(mock_create_folder):
    mock_create_folder.return_value = None
    respond = MagicMock()
    ack = MagicMock()

    incident_helper.handle_products(MagicMock(), MagicMock(), respond, ack, "create", ["foo", "bar"], {})
    mock_create_folder.assert_called_once_with("foo bar", ANY)

    respond.assert_called_once_with("Failed to create product `foo bar`.")


@pytest.mark.parametrize("action", ["add", "show", "help", "bogus"])
def test_handle_updates_answers_every_action_with_the_status_update_pointer(action):
    """Every updates action replies once with the EN/FR pointer to /sre incident status-update.

    The client is a mock so any modal or channel post would be recorded; none happens.
    """
    client = MagicMock()
    respond = MagicMock()
    ack = MagicMock()
    incident_helper.handle_updates(client, {"channel_id": "channel_id"}, respond, ack, action, [], {})
    respond.assert_called_once_with(
        "`/sre incident updates` has been retired. "
        "Use `/sre incident status-update` to draft, review and approve a public status update."
        "\n\n"
        "`/sre incident updates` a été retirée. "
        "Utilisez `/sre incident status-update` pour rédiger, réviser et approuver une mise à jour publique."
    )
    client.views_open.assert_not_called()
    client.chat_postMessage.assert_not_called()
