"""The incident card's Roles, Status, Severity and Details / Détails buttons on Slack.

Each button opens an existing modal on the card's incident (decisions/incident-management.md,
the incident card): Roles the roles modal, Status and Severity that field's update modal on
its own, Details / Détails the incident information modal. The listener acks first, then
looks up the clicker's language, since a click names none: the reply interface's per-user
lookup (decisions/i18n.md), matched by the language policy; a failed lookup answers in the
instance's first language (decisions/languages.md). The incident is found from the card's
channel as the commands find it, with their checks; a button carries its incident's id, and a
channel now bound to another incident is refused. Refusals are told to the clicker privately.

The link buttons' acknowledgement stays in ``slack_card.py`` with the layout; these listeners
live here because they open the show and roles modals, whose modules import the layout.
"""

from collections.abc import Callable, Mapping
from typing import Any

import structlog

from contracts.services import ServiceScopeOpener
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender
from features.incident.response.entrypoints.scope import language_policy
from features.incident.response.entrypoints.slack_card import (
    CARD_DETAILS_ACTION_ID,
    CARD_ROLES_ACTION_ID,
    CARD_SEVERITY_ACTION_ID,
    CARD_STATUS_ACTION_ID,
)
from features.incident.response.entrypoints.slack_roles import open_roles_from_card
from features.incident.response.entrypoints.slack_show import open_from_card
from features.incident.response.entrypoints.slack_show_views import Field

logger = structlog.get_logger()

# The field each update button opens; Details opens the information modal (no field).
_FIELDS: Mapping[str, Field | None] = {
    CARD_STATUS_ACTION_ID: Field.STATUS,
    CARD_SEVERITY_ACTION_ID: Field.SEVERITY,
    CARD_DETAILS_ACTION_ID: None,
}


def register_card_actions(registrar: SlackCommandRegistrar, scopes: ServiceScopeOpener) -> None:
    """Register the card's Roles, Status, Severity and Details / Détails buttons, once each at startup.

    Args:
        registrar: Slack command registrar; a second registration of an id aborts boot.
        scopes: Opens the service scope the incident store is built in.
    """

    def _press(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_card_press(ack, body, registrar.reply, scopes)

    for action_id in (CARD_ROLES_ACTION_ID, *_FIELDS):
        registrar.register_block_action(action_id, _press)


def handle_card_press(ack: Callable[..., Any], body: dict[str, Any], reply: SlackReplySender, scopes: ServiceScopeOpener) -> None:
    """Handle a click on one of the card's control buttons: open its modal in the clicker's language.

    Args:
        ack: Bolt ack callable, called first.
        body: The ``block_actions`` payload of a button on the card's message.
        reply: Interface used to look up the clicker's language, open the modal and tell the clicker.
        scopes: Opens the service scope the incident store is built in.
    """
    ack()
    action = (body.get("actions") or [{}])[0]
    action_id = str(action.get("action_id", ""))
    incident_id = str(action.get("value", ""))
    channel = body.get("channel") or {}
    channel_id = str(channel.get("id", ""))
    user_id = str((body.get("user") or {}).get("id", ""))
    trigger_id = str(body.get("trigger_id", ""))
    log = logger.bind(operation="incident_card_press", action_id=action_id, user_id=user_id, channel_id=channel_id)
    if not channel_id or not trigger_id or not incident_id:
        log.warning("incident_card_press_unreadable")
        return

    looked_up = reply.user_locale(user_id=user_id)
    if not looked_up.is_success:
        log.info("incident_card_press_locale_unknown", error_code=looked_up.error_code)
    languages = language_policy(scopes).reply_languages(looked_up.data if looked_up.is_success else None)[:1]

    if action_id == CARD_ROLES_ACTION_ID:
        open_roles_from_card(
            reply,
            scopes,
            trigger_id=trigger_id,
            channel_id=channel_id,
            channel_name=str(channel.get("name") or ""),
            user_id=user_id,
            languages=languages,
            incident_id=incident_id,
        )
        return
    open_from_card(
        reply,
        scopes,
        trigger_id=trigger_id,
        channel_id=channel_id,
        user_id=user_id,
        locales=languages,
        incident_id=incident_id,
        field=_FIELDS.get(action_id),
    )
