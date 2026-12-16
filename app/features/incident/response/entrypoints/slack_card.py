"""The incident card on Slack: its Block Kit layout and the acknowledgement of its link buttons.

``SlackCardRenderer`` lays an ``IncidentCard`` out (decisions/incident-management.md,
the incident card): the title as the header, the severity as the warning section
when rated, the status and the set roles as fields, the source alert, then one row of
buttons: links to the video call and the report, Roles, Status and Severity (left out
once the incident is closed) and Details / Détails, and a context line pointing to
``/sre incident help``. The control buttons carry the incident's id as their value and no
style (Slack keeps primary for one confirming action per set); their listeners are in
``slack_card_actions.py``. Bot-written labels carry every language of the conversation
in order, joined by " / " when they fit (``slack_labels.capped_label``), the severity
line included (its level once, in the first language's punctuation); other lines carry
one line per language; what people wrote (the title) and links appear once
(decisions/languages.md). The notification text is the title.

A button that opens a URL still sends Slack an interaction payload, and Slack shows
the person a warning when the app does not acknowledge it (Block Kit reference,
button element), so ``register_card`` acknowledges the two link buttons.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contracts.slack.registrar import SlackCommandRegistrar
from features.incident.core.api import MessageReference
from features.incident.core.api import translate as t
from features.incident.response.entrypoints.slack_declare_texts import severity_label
from features.incident.response.entrypoints.slack_labels import SLACK_BUTTON_CAP, capped_label
from features.incident.response.service.card import IncidentCard, RenderedCard

CARD_DOMAIN = "incident_response.card"
ROLE_LABEL_DOMAIN = "incident_response.roles.label"
CARD_REPORT_ACTION_ID = "incident.response.card.report"
CARD_MEET_ACTION_ID = "incident.response.card.meet"
CARD_ROLES_ACTION_ID = "incident.response.card.roles"
CARD_STATUS_ACTION_ID = "incident.response.card.status"
CARD_SEVERITY_ACTION_ID = "incident.response.card.severity"
CARD_DETAILS_ACTION_ID = "incident.response.card.details"

# The control buttons in their order, each with its label's catalogue key; the last stays on a closed card.
_CHANGE_BUTTONS = (
    (CARD_ROLES_ACTION_ID, "roles"),
    (CARD_STATUS_ACTION_ID, "status"),
    (CARD_SEVERITY_ACTION_ID, "severity_label"),
)
_DETAILS_BUTTON = (CARD_DETAILS_ACTION_ID, "details")

# Slack's limit on a header block's text (Block Kit reference).
SLACK_HEADER_CAP = 150

# Slack's limit on one section field's text (Block Kit reference).
SLACK_FIELD_CAP = 2000


class SlackCardRenderer:
    """``CardRenderer`` for Slack: Block Kit from the ``incident_response`` catalogue."""

    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        """Lay ``card`` out with its labels in ``languages``, in order."""
        blocks: list[Mapping[str, object]] = [_header(card.title)]
        if card.severity is not None:
            blocks.append(_section(_severity_line(severity_label(card.severity), languages)))
        blocks.append({"type": "section", "fields": _fields(card, languages)})
        if card.source_alert is not None:
            blocks.append(_section(_source_alert(card.source_alert, languages)))
        blocks.append({"type": "actions", "elements": [*_link_buttons(card, languages), *_control_buttons(card, languages)]})
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": _lines(languages, "help")}]})
        return RenderedCard(text=card.title, blocks=tuple(blocks))


def register_card(registrar: SlackCommandRegistrar) -> None:
    """Acknowledge the card's link buttons, which open their URL in the person's browser."""

    def _ack_only(ack: Callable[..., Any], **_: Any) -> None:
        ack()

    registrar.register_block_action(CARD_REPORT_ACTION_ID, _ack_only)
    registrar.register_block_action(CARD_MEET_ACTION_ID, _ack_only)


def _header(title: str) -> dict[str, object]:
    text = title if len(title) <= SLACK_HEADER_CAP else f"{title[: SLACK_HEADER_CAP - 1]}…"
    return {"type": "header", "text": {"type": "plain_text", "text": text}}


def _section(text: str) -> dict[str, object]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _fields(card: IncidentCard, languages: Sequence[str]) -> list[dict[str, object]]:
    status = _field(_label(languages, f"{CARD_DOMAIN}.status", cap=SLACK_FIELD_CAP), card.status.value)
    roles = [
        _field(_label(languages, f"{ROLE_LABEL_DOMAIN}.{role.value}", cap=SLACK_FIELD_CAP), f"<@{holder}>")
        for role, holder in card.roles
    ]
    return [status, *roles]


def _field(label: str, value: str) -> dict[str, object]:
    return {"type": "mrkdwn", "text": f"*{label}*\n{value}"[:SLACK_FIELD_CAP]}


def _source_alert(alert: MessageReference, languages: Sequence[str]) -> str:
    label = _label(languages, f"{CARD_DOMAIN}.source_alert", cap=SLACK_FIELD_CAP)
    if alert.url:
        link = f"<{alert.url}|{_label(languages, f'{CARD_DOMAIN}.view_alert', cap=SLACK_FIELD_CAP)}>"
    else:
        link = f"<#{alert.conversation_id}>"
    return f"*{label}*\n{link}"


def _link_buttons(card: IncidentCard, languages: Sequence[str]) -> list[dict[str, object]]:
    links = ((CARD_MEET_ACTION_ID, "video_call", card.video_call_url), (CARD_REPORT_ACTION_ID, "report", card.report_url))
    return [
        {
            "type": "button",
            "action_id": action_id,
            "text": {"type": "plain_text", "text": _label(languages, f"{CARD_DOMAIN}.{key}", cap=SLACK_BUTTON_CAP)},
            "url": url,
        }
        for action_id, key, url in links
        if url
    ]


def _control_buttons(card: IncidentCard, languages: Sequence[str]) -> list[dict[str, object]]:
    controls = (*_CHANGE_BUTTONS, _DETAILS_BUTTON) if card.status.is_open else (_DETAILS_BUTTON,)
    return [
        {
            "type": "button",
            "action_id": action_id,
            "text": {"type": "plain_text", "text": _label(languages, f"{CARD_DOMAIN}.{key}", cap=SLACK_BUTTON_CAP)},
            "value": card.incident_id,
        }
        for action_id, key in controls
    ]


def _severity_line(severity: str, languages: Sequence[str]) -> str:
    """One warning line: the label in every language, the level once, in the first language's punctuation."""
    label = _label(languages, f"{CARD_DOMAIN}.severity_label", cap=SLACK_FIELD_CAP)
    full_key = f"{CARD_DOMAIN}.severity"
    return t(full_key, languages[0], full_key, label=label, severity=severity)


def _label(languages: Sequence[str], full_key: str, *, cap: int) -> str:
    return capped_label([t(full_key, language, full_key) for language in languages], cap=cap)


def _lines(languages: Sequence[str], key: str, **variables: str) -> str:
    full_key = f"{CARD_DOMAIN}.{key}"
    return "\n".join(t(full_key, language, full_key, **variables) for language in languages)
