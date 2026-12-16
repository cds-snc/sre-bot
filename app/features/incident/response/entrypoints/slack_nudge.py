"""Slack entry points of the stale nudge: the daily run, its notice and the ignore button.

The notice is posted in the conversation's shared languages, in order
(decisions/languages.md). Each button carries the action id of the plugin that answers it
(decisions/transport-slack.md): archive (``slack_archive.py``) and ignore are this
plugin's, schedule is ``incident.postmortem``'s, shown only while that plugin is loaded
(the host's ``EnabledPlugins``, decisions/plugins.md). Ignore also answers the attachment
notices already posted, through the ``archive_channel`` alias scoped to its value: it
replaces the notice with who ignored it, in the instance languages since a button press
names no locale, and delays nothing.
"""

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog

from contracts.coordination import ConditionalWriteStore
from contracts.languages import LanguagePolicy, MultilingualText
from contracts.plugins.enablement import EnabledPlugins
from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender
from contracts.workplace import ConfiguredSystems
from features.incident.common.vocabulary import POSTMORTEM_PLUGIN, SCHEDULE_POSTMORTEM_ACTION_ID
from features.incident.core.api import ConversationReference
from features.incident.core.api import translate as t
from features.incident.response import providers
from features.incident.response.entrypoints.scope import language_policy, shared_languages
from features.incident.response.entrypoints.slack_archive import ARCHIVE_ACTION_ID
from features.incident.response.entrypoints.slack_labels import SLACK_BUTTON_CAP, capped_label
from features.incident.response.service.nudge import NudgeNotice, nudge_stale_incidents

logger = structlog.get_logger()

STALE_DOMAIN = "incident_response.stale"
NOTICE_IGNORED_EVENT = "incident_channel_archive_delayed"
IGNORE_ACTION_ID = "incident.response.ignore"
# Block and attachment actions share one id namespace; this id only carries the alias.
IGNORE_ATTACHMENT_ID = "incident.response.ignore_attachment"
LEGACY_IGNORE_VALUES = {"archive_channel": ("ignore",)}


def register_stale_notice(registrar: SlackCommandRegistrar, scopes: ServiceScopeOpener) -> None:
    """Register the ignore button of the stale notice, new and already posted."""

    def _press(ack: Callable[..., Any], body: dict[str, Any], respond: Callable[..., Any]) -> None:
        handle_ignore_press(ack, body, respond, registrar.reply, scopes)

    registrar.register_block_action(IGNORE_ACTION_ID, _press)
    registrar.register_attachment_action(IGNORE_ATTACHMENT_ID, _press, legacy_callback_values=LEGACY_IGNORE_VALUES)


def run_stale_nudge(scopes: ServiceScopeOpener, *, stale_after_days: int) -> None:
    """Run the nudge once, in one service scope and one event loop; the schedule button shows while incident.postmortem is loaded."""
    with scopes.create_scope() as services:
        policy = services.get(LanguagePolicy)
        schedule = services.get(EnabledPlugins).is_enabled(POSTMORTEM_PLUGIN)
        ports = providers.nudge_ports(
            services.get(RecordStore), services.get(ConditionalWriteStore), services.get(ConfiguredSystems)
        )

        def notice(conversation: ConversationReference) -> NudgeNotice:
            return stale_notice(shared_languages(policy, conversation), days=stale_after_days, schedule=schedule)

        asyncio.run(nudge_stale_incidents(ports, notice, at=datetime.now(UTC), stale_after=timedelta(days=stale_after_days)))


def stale_notice(languages: Sequence[str], *, days: int, schedule: bool = True) -> NudgeNotice:
    """Render the notice: what is quiet and since when, the question, and its buttons.

    The schedule button is incident.postmortem's: ``schedule`` false leaves it out, for a
    process where that plugin is not enabled (decisions/incident-management.md, common/).
    """
    buttons = [_button(languages, "archive", ARCHIVE_ACTION_ID, "archive", style="danger")]
    if schedule:
        buttons.append(_button(languages, "schedule", SCHEDULE_POSTMORTEM_ACTION_ID, "schedule_retro", style="primary"))
    buttons.append(_button(languages, "ignore", IGNORE_ACTION_ID, "ignore"))
    text = MultilingualText.of(languages, lambda language: _t("notice", language, days=str(days)))
    question = MultilingualText.of(languages, lambda language: _t("question", language))
    return NudgeNotice(
        text=text,
        blocks=(
            _section(text),
            _section(question),
            {"type": "actions", "elements": buttons},
        ),
    )


def handle_ignore_press(
    ack: Callable[..., Any],
    body: dict[str, Any],
    respond: Callable[..., Any],
    reply: SlackReplySender,
    scopes: ServiceScopeOpener,
) -> None:
    """Ack, then replace the notice, its buttons included, with who ignored it, and send one event.

    The payload is ``block_actions`` or ``interactive_message``; a notice that cannot be
    replaced is told to the presser through ``respond``.
    """
    ack()
    channel_id = str(body["channel"]["id"])
    user_id = str(body["user"]["id"])
    message_ts = str(body.get("message_ts") or body.get("container", {}).get("message_ts") or "")
    languages = language_policy(scopes).reply_languages(None)
    updated = reply.update_message(
        channel_id=channel_id, ts=message_ts, text=_lines("ignored", languages, user=f"<@{user_id}>"), attachments=(), blocks=()
    )
    if not updated.is_success:
        logger.warning("incident_stale_notice_ignore_failed", channel_id=channel_id, error_code=updated.error_code)
        respond(_lines("ignore_failed", languages))
        return
    event = {"conversation_id": channel_id, "user_id": user_id, "at": datetime.now(UTC).isoformat()}
    asyncio.run(providers.response_event_sink().send(NOTICE_IGNORED_EVENT, event))


def _section(text: MultilingualText) -> dict[str, object]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text.plain_text()}}


def _button(languages: Sequence[str], key: str, action_id: str, value: str, *, style: str | None = None) -> dict[str, object]:
    label = capped_label([_t(f"button.{key}", language) for language in languages], cap=SLACK_BUTTON_CAP)
    text = {"type": "plain_text", "text": label}
    button: dict[str, object] = {"type": "button", "action_id": action_id, "value": value, "text": text}
    return button if style is None else {**button, "style": style}


def _lines(key: str, languages: Sequence[str], **variables: str) -> str:
    return "\n".join(_t(key, language, **variables) for language in languages)


def _t(key: str, locale: str, **variables: str) -> str:
    """Translate ``key`` of the stale notice catalogue; the key itself is the neutral fallback (decisions/i18n.md)."""
    full_key = f"{STALE_DOMAIN}.{key}"
    return t(full_key, locale, full_key, **variables)
