"""Webhook helper functions for the SRE Bot."""

from contracts.services import ServiceScopeOpener
from modules.slack import webhooks, webhooks_create, webhooks_list

help_text = """
\n `/sre webhooks`
\n      - lists webhooks for the current channel (if any)
\n      - lister les webhooks pour le canal actuel (le cas échéant)
\n `/sre webhooks create`
\n      - create a new webhook
\n      - créer un nouveau webhook
\n `/sre webhooks help`
\n      - show this help text
\n      - montrer ce texte d'aide
\n `/sre webhooks list`
\n      - lists webhooks
\n      - lister les webhooks
"""

# see 4 webhooks at a time. This is done to avoid hitting the 100 block size limit and for the view to be more managable to see.
# has to be divisible by 4 since each webhook is 4 blocks
MAX_BLOCK_SIZE = 16


def register(bot, scopes: ServiceScopeOpener):
    # Bolt passes listener arguments by name, so the scope opener is bound here.
    def create_webhook_submitted(ack, view, body, client, say):
        webhooks_create.handle_create_webhook_action(ack, view, body, client, say, scopes)

    def toggle_webhook_pressed(ack, body, client):
        webhooks_list.toggle_webhook(ack, body, client, scopes)

    bot.view("create_webhooks_view")(create_webhook_submitted)
    bot.action("toggle_webhook")(toggle_webhook_pressed)
    bot.action("reveal_webhook")(webhooks_list.reveal_webhook)
    bot.action("next_page")(webhooks_list.next_page)
    bot.action("channel")(ack_action)
    bot.action("hook_type")(ack_action)


def ack_action(ack):
    ack()


def handle_webhook_command(args, client, body, respond):
    if len(args) == 0:
        try:
            hooks = webhooks.lookup_webhooks("channel", body["channel_id"])
        except webhooks.WebhookStoreUnavailableError:
            respond(webhooks_list.STORE_UNAVAILABLE_MESSAGE)
            return
        if hooks:
            webhooks_list.list_all_webhooks(
                client,
                body,
                0,
                MAX_BLOCK_SIZE,
                "all",
                hooks,
                channel=body["channel_id"],
            )
        else:
            respond("No webhooks found for this channel. Type `/sre webhooks help` to see a list of commands.")
        return

    action, *args = args
    match action:
        case "create":
            webhooks_create.create_webhook_modal(client, body)
        case "help":
            respond(help_text)
        case "list":
            try:
                hooks = webhooks.list_all_webhooks()
            except webhooks.WebhookStoreUnavailableError:
                respond(webhooks_list.STORE_UNAVAILABLE_MESSAGE)
                return
            if hooks:
                webhooks_list.list_all_webhooks(client, body, 0, MAX_BLOCK_SIZE, "all", hooks)
            else:
                respond("No webhooks found.")
        case _:
            respond(
                f"Unknown command: `{action}`. "
                "Type `/sre webhooks help` to see a list of commands.\n"
                f"Commande inconnue: `{action}`. "
                "Tapez `/sre webhooks help` pour voir une liste de commandes."
            )
