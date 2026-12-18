from unittest.mock import MagicMock, patch

from capabilities.webhooks.api import WebhookCreation
from contracts.records import RecordStore
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from infrastructure.records.in_memory import InMemoryRecordStore
from modules.slack import webhooks_create
from server.configured_systems import StaticConfiguredSystems
from tests.factories.services import FakeServiceScopeOpener
from tests.modules.slack.test_webhooks_list import helper_generate_view


def _scopes() -> FakeServiceScopeOpener:
    """The handler's service scope: an in-memory audit store and the configured Slack tenant."""
    return FakeServiceScopeOpener(
        {RecordStore: InMemoryRecordStore(), ConfiguredSystems: StaticConfiguredSystems({WorkplaceSystem.SLACK: "T0TENANT"})}
    )


def test_create_webhook_modal():
    client = MagicMock()
    body = MagicMock()
    webhooks_create.create_webhook_modal(client, body)
    client.views_open.assert_called()


def test_create_webhook_with_illegal_name():
    ack = MagicMock()
    view = helper_generate_view("!@#$%%^&*()_+-=[]{};':,./<>?\\|`~")
    webhooks_create.handle_create_webhook_action(
        ack,
        view,
        MagicMock(),
        MagicMock(),
        MagicMock(),
        MagicMock(),
    )
    ack.assert_any_call(
        response_action="errors",
        errors={"name": "Description must only contain number and letters"},
    )


def test_create_webhook_with_long_name():
    ack = MagicMock()
    view = helper_generate_view("a" * 81)
    webhooks_create.handle_create_webhook_action(
        ack,
        view,
        MagicMock(),
        MagicMock(),
        MagicMock(),
        MagicMock(),
    )
    ack.assert_any_call(
        response_action="errors",
        errors={"name": "Description must be less than 80 characters"},
    )


@patch("modules.slack.webhooks_create.logger")
@patch("modules.slack.webhooks_create.webhooks.create_webhook")
def test_create_webhook_with_existing_webhook(create_webhook_mock, logger_mock):
    create_webhook_mock.return_value = WebhookCreation(instance_ref="ref-1", id="id")
    ack = MagicMock()
    view = helper_generate_view("foo")
    body = {"user": {"id": "user", "team_id": "T0TENANT"}}
    client = MagicMock()
    client.conversations_info.return_value = {"ok": True, "channel": {"id": "channel", "is_member": True}}
    say = MagicMock()
    bound_logger = MagicMock()
    logger_mock.bind.return_value = bound_logger
    webhooks_create.handle_create_webhook_action(
        ack,
        view,
        body,
        client,
        say,
        _scopes(),
    )
    create_webhook_mock.assert_called_with("channel", "user", "foo", "alert", tenant="T0TENANT")
    bound_logger.info.assert_called_with(
        "webhook_creation_success",
        instance_ref="ref-1",
        webhook_type="alert",
        channel="channel",
        user="user",
        name="foo",
    )

    say.assert_called_with(
        channel="channel",
        text="<@user> created a new SRE-Bot webhook: foo",
    )

    client.chat_postEphemeral.assert_called_with(
        channel="channel",
        user="user",
        text="Webhook created with url: https://sre-bot.cdssandbox.xyz/hook/id",
    )


@patch("modules.slack.webhooks_create.logger")
@patch("modules.slack.webhooks_create.webhooks.create_webhook")
def test_create_webhook_with_creation_error(create_webhook_mock, logger_mock):
    create_webhook_mock.return_value = WebhookCreation(instance_ref="ref-1", id=None)
    ack = MagicMock()
    view = helper_generate_view("foo")
    body = {"user": {"id": "user", "team_id": "T0TENANT"}}
    client = MagicMock()
    client.conversations_info.return_value = {"ok": True, "channel": {"id": "channel", "is_member": True}}
    say = MagicMock()
    bound_logger = MagicMock()
    logger_mock.bind.return_value = bound_logger
    webhooks_create.handle_create_webhook_action(
        ack,
        view,
        body,
        client,
        say,
        _scopes(),
    )
    create_webhook_mock.assert_called_with("channel", "user", "foo", "alert", tenant="T0TENANT")
    bound_logger.error.assert_called_with("webhook_creation_failure", channel="channel", user="user", name="foo")

    client.chat_postEphemeral.assert_called_with(
        channel="channel",
        user="user",
        text="Something went wrong creating the webhook",
    )
