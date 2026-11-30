"""Slack entry point for timeline capture: the floppy-disk reaction, added and removed.

Each listener acks, returns at once for any other emoji, and runs the capture service
(service/capture.py) at the sync Bolt edge with ``asyncio.run``. A success and a
conversation that is not an incident's are silent. Anything else is told to the person who
reacted in one private notice: an event names no locale, so it is in the instance languages
(decisions/languages.md). An error the ports do not classify (a connection error or a
timeout on the Slack client) leaves the outcome unknown: the notice says unconfirmed and
the error goes on to Bolt.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import Any

import structlog

from contracts.coordination import ConditionalWriteStore
from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.core.api import ConversationReference, slack_message_posted_at
from features.incident.core.api import translate as t
from features.incident.response import providers
from features.incident.response.entrypoints.scope import language_policy
from features.incident.response.service.capture import CaptureOutcome, CaptureResult, capture_message, remove_message

logger = structlog.get_logger()

CAPTURE_DOMAIN = "incident_response.capture"
CAPTURE_REACTION = "floppy_disk"
_SAVE = "save"
_REMOVE = "remove"
_SILENT = frozenset({CaptureOutcome.DONE, CaptureOutcome.IGNORED})


def register_capture(registrar: SlackCommandRegistrar, scopes: ServiceScopeOpener) -> None:
    """Register the listeners of ``reaction_added`` and ``reaction_removed``.

    Args:
        registrar: Slack command registrar.
        scopes: Opens the service scope the capture's ports are built in.
    """

    def _added(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_reaction(ack, body, _SAVE, registrar.reply, scopes)

    def _removed(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_reaction(ack, body, _REMOVE, registrar.reply, scopes)

    registrar.register_event("reaction_added", _added)
    registrar.register_event("reaction_removed", _removed)


def handle_reaction(
    ack: Callable[..., Any], body: dict[str, Any], action: str, reply: SlackReplySender, scopes: ServiceScopeOpener
) -> None:
    """Ack, then save or remove the message a floppy disk was put on or taken off.

    Args:
        ack: Bolt ack callable, called first.
        body: The Events API callback; carries the event and its id.
        action: ``save`` or ``remove``.
        reply: Sends the private notice.
        scopes: Opens the service scope the capture's ports are built in.
    """
    ack()
    event: dict[str, Any] = body["event"]
    if event.get("reaction") != CAPTURE_REACTION:
        return
    item: dict[str, Any] = event.get("item") or {}
    channel_id = str(item.get("channel") or "")
    message_ts = str(item.get("ts") or "")
    posted_at = slack_message_posted_at(message_ts)
    if item.get("type", "message") != "message" or not channel_id or posted_at is None:
        logger.info("incident_capture_not_a_message", item_type=item.get("type"), channel_id=channel_id)
        return
    user_id = str(event.get("user") or "")
    try:
        result = _capture(scopes, action, channel_id, message_ts, posted_at, str(body["event_id"]))
    except Exception:
        _notify(reply, scopes, action, channel_id, user_id, CaptureResult(CaptureOutcome.UNCONFIRMED))
        raise
    if result.outcome not in _SILENT:
        _notify(reply, scopes, action, channel_id, user_id, result)


def _capture(
    scopes: ServiceScopeOpener, action: str, channel_id: str, message_ts: str, posted_at: datetime, event_id: str
) -> CaptureResult:
    with scopes.create_scope() as services:
        systems = services.get(ConfiguredSystems)
        ports = providers.capture_ports(services.get(RecordStore), services.get(ConditionalWriteStore), systems)
        conversation = ConversationReference(
            system=WorkplaceSystem.SLACK, tenant=systems.tenants()[WorkplaceSystem.SLACK], vendor_id=channel_id
        )
        if action == _SAVE:
            return asyncio.run(capture_message(ports, conversation, message_ts, event_id=event_id))
        return asyncio.run(remove_message(ports, conversation, message_ts, posted_at, event_id=event_id))


def _notify(
    reply: SlackReplySender, scopes: ServiceScopeOpener, action: str, channel_id: str, user_id: str, result: CaptureResult
) -> None:
    """Tell the person who reacted, privately, what happened to their capture or removal."""
    if not user_id:
        logger.error("incident_capture_notice_failed", channel_id=channel_id, action=action, reason="no_reacting_user")
        return
    key = f"{action}_{result.outcome.value}"
    text = "\n".join(
        _t(key, language, link=result.link or _t("this_message", language))
        for language in language_policy(scopes).reply_languages(None)
    )
    sent = reply.post_ephemeral(channel_id=channel_id, user_id=user_id, text=text)
    if not sent.is_success:
        logger.error("incident_capture_notice_failed", channel_id=channel_id, action=action, error_code=sent.error_code)


def _t(key: str, locale: str, **variables: str) -> str:
    """Translate ``key`` of the capture catalogue; the key itself is the neutral fallback (decisions/i18n.md)."""
    full_key = f"{CAPTURE_DOMAIN}.{key}"
    return t(full_key, locale, full_key, **variables)
