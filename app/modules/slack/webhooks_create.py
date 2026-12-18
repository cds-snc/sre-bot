"""Slack utilities for creating webhooks."""

import re

from slack_sdk.errors import SlackApiError
from structlog import get_logger

from capabilities.webhooks.api import CREATE_ACTION, record_legacy_admin_change
from contracts.operations.codes import ErrorCode
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from modules.slack import webhooks

logger = get_logger()

CHANNEL_REFUSED_TEXT = (
    "I can't post in <#{channel}>, so no webhook was created. Pick a public channel, or add the SRE bot to"
    " the private channel first, then create the webhook again."
)


def _channel_refusal(client, channel: str) -> str | None:
    """Why the bot cannot post in ``channel``, or ``None`` once it can (joining a public channel it is not in).

    Slack's ``conversations.join`` joins public channels only and answers
    ``method_not_supported_for_channel_type`` for a private channel, a DM or a group DM, so the channel
    is read first: an archived channel, or a private one the bot is not in, is refused before any
    webhook is created.
    """
    try:
        info = client.conversations_info(channel=channel).get("channel") or {}
    except SlackApiError as exc:
        return str(exc.response.get("error") or "conversations_info_failed")
    if info.get("is_archived"):
        return "is_archived"
    if info.get("is_member"):
        return None
    if info.get("is_private") or info.get("is_im") or info.get("is_mpim"):
        return "not_in_channel"
    try:
        client.conversations_join(channel=channel)
    except SlackApiError as exc:
        return str(exc.response.get("error") or "conversations_join_failed")
    return None


def handle_create_webhook_action(ack, view, body, client, say, scopes: ServiceScopeOpener):
    ack()
    log = logger.bind(
        user_id=body["user"]["id"],
    )
    errors = {}

    name = view["state"]["values"]["name"]["name"]["value"]
    channel = view["state"]["values"]["channel"]["channel"]["selected_channel"]
    hook_type = view["state"]["values"]["hook_type"]["hook_type"]["selected_option"]["value"]
    hook_type = hook_type if hook_type else "alert"
    hook_type = hook_type.lower()
    user = body["user"]["id"]

    if not re.match(r"^[\w\-\s]+$", name):
        errors["name"] = "Description must only contain number and letters"
    if len(name) > 80:
        errors["name"] = "Description must be less than 80 characters"
    if len(errors) > 0:
        ack(response_action="errors", errors=errors)
        return

    refusal = _channel_refusal(client, channel)
    if refusal is not None:
        log.warning("webhook_creation_channel_refused", channel=channel, slack_error=refusal)
        client.chat_postMessage(channel=user, text=CHANNEL_REFUSED_TEXT.format(channel=channel))
        return

    with scopes.create_scope() as services:
        tenant = services.get(ConfiguredSystems).tenants()[WorkplaceSystem.SLACK]
    creation = webhooks.create_webhook(channel, user, name, hook_type, tenant=tenant)
    id = creation.id
    record_legacy_admin_change(
        scopes,
        body,
        CREATE_ACTION,
        creation.instance_ref,
        1 if id else None,
        error_code=None if id else ErrorCode.CREATE_FAILED,
    )
    if id:
        message = f"Webhook created with url: https://sre-bot.cdssandbox.xyz/hook/{id}"
        log.info(
            "webhook_creation_success",
            instance_ref=creation.instance_ref,
            webhook_type=hook_type,
            channel=channel,
            user=user,
            name=name,
        )
        say(channel=channel, text=f"<@{user}> created a new SRE-Bot webhook: {name}")
    else:
        message = "Something went wrong creating the webhook"
        log.error(
            "webhook_creation_failure",
            channel=channel,
            user=user,
            name=name,
        )
        say(
            channel=channel,
            text=f"Something went wrong creating the webhook: {name}",
        )

    client.chat_postEphemeral(
        channel=channel,
        user=user,
        text=message,
    )


def create_webhook_modal(client, body):
    client.views_open(
        trigger_id=body["trigger_id"],
        view={
            "type": "modal",
            "callback_id": "create_webhooks_view",
            "title": {"type": "plain_text", "text": "SRE - Create a webhook"},
            "submit": {"type": "plain_text", "text": "Create"},
            "blocks": [
                {
                    "type": "header",
                    "text": {
                        "type": "plain_text",
                        "text": "Create a new webhook by filling out the fields below:",
                        "emoji": True,
                    },
                },
                {
                    "block_id": "name",
                    "type": "input",
                    "element": {
                        "type": "plain_text_input",
                        "action_id": "name",
                    },
                    "label": {
                        "type": "plain_text",
                        "text": "Short description (ex: notify prod alerts)",
                    },
                },
                {
                    "type": "section",
                    "text": {
                        "type": "plain_text",
                        "text": "Select a channel for the webhook",
                        "emoji": True,
                    },
                },
                {
                    "type": "actions",
                    "block_id": "channel",
                    "elements": [
                        {
                            "type": "channels_select",
                            "placeholder": {
                                "type": "plain_text",
                                "text": "Select a channel for the webhook",
                                "emoji": True,
                            },
                            "initial_channel": body["channel_id"],
                            "action_id": "channel",
                        }
                    ],
                },
                {
                    "type": "section",
                    "text": {
                        "type": "plain_text",
                        "text": "Select a type of webhook (defaults to alert)",
                        "emoji": True,
                    },
                },
                {
                    "type": "actions",
                    "block_id": "hook_type",
                    "elements": [
                        {
                            "type": "static_select",
                            "placeholder": {
                                "type": "plain_text",
                                "text": "Select a type",
                                "emoji": True,
                            },
                            "options": [
                                {
                                    "text": {"type": "plain_text", "text": "Alert"},
                                    "value": "alert",
                                },
                                {
                                    "text": {"type": "plain_text", "text": "Info"},
                                    "value": "info",
                                },
                            ],
                            "initial_option": {
                                "text": {"type": "plain_text", "text": "Alert"},
                                "value": "alert",
                            },
                            "action_id": "hook_type",
                        }
                    ],
                },
            ],
        },
    )
