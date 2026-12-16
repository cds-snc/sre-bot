"""The incident card on Slack: what it shows, in which languages, within Block Kit's limits.

``IncidentCard.of`` builds the card from a record and ``SlackCardRenderer`` lays it
out from the real ``incident_response`` catalogue, so the assertions read the
rendered blocks. No stub: both are pure. The worst case sets every field a card
shows with the longest values a record holds, and checks Slack's limits on the
result: at most 50 blocks, 3000 characters in a text, 2000 in a field, 150 in the
header and 75 in a button label.
"""

from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentStatus, Severity
from features.incident.core.api import Incident, MessageReference, ReportReference, VideoCallReference
from features.incident.response.entrypoints.slack_card import (
    CARD_DETAILS_ACTION_ID,
    CARD_MEET_ACTION_ID,
    CARD_REPORT_ACTION_ID,
    CARD_ROLES_ACTION_ID,
    CARD_SEVERITY_ACTION_ID,
    CARD_STATUS_ACTION_ID,
    SlackCardRenderer,
)
from features.incident.response.service.card import IncidentCard
from tests.factories.incident import GOOGLE_TENANT, SLACK_TENANT

pytestmark = pytest.mark.unit

AT = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)
REPORT = ReportReference(
    system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="D0REPORT", url="https://docs.example/d/D0REPORT"
)
CALL = VideoCallReference(
    system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="spaces/call-1", url="https://meet.example/abc-defg-hij"
)
ALERT = MessageReference(
    system=WorkplaceSystem.SLACK,
    tenant=SLACK_TENANT,
    conversation_id="C0ALERTS",
    message_id="1700000000.000100",
    url="https://slack.example/archives/C0ALERTS/p1700000000000100",
)
BOTH = ("en-US", "fr-FR")


def _incident(**changes: Any) -> Incident:
    fields: dict[str, Any] = {
        "id": "inc-1",
        "title": "Payments down",
        "status": IncidentStatus.OPEN,
        "declared_by": "U0DECLARER",
        "declared_at": AT,
        "security_incident": False,
        "incident_commander": "U0DECLARER",
    }
    return Incident(**(fields | changes))


def _render(incident: Incident, languages: tuple[str, ...] = BOTH) -> list[dict[str, Any]]:
    return [dict(block) for block in SlackCardRenderer().render(IncidentCard.of(incident), languages).blocks]


def _texts(node: object) -> Iterator[str]:
    """Every string a person reads in the blocks: text objects, fields and button labels."""
    if isinstance(node, Mapping):
        if node.get("type") in ("mrkdwn", "plain_text") and isinstance(node.get("text"), str):
            yield cast(str, node["text"])
        for value in node.values():
            yield from _texts(value)
    elif isinstance(node, Sequence) and not isinstance(node, str):
        for item in node:
            yield from _texts(item)


def _all_text(blocks: list[dict[str, Any]]) -> str:
    return "\n".join(_texts(blocks))


def _buttons(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [element for block in blocks if block["type"] == "actions" for element in block["elements"]]


def test_the_card_opens_with_the_title_as_its_header() -> None:
    blocks = _render(_incident())

    assert blocks[0] == {"type": "header", "text": {"type": "plain_text", "text": "Payments down"}}


def test_a_rated_severity_shows_as_one_warning_line_with_every_language_in_its_label() -> None:
    blocks = _render(_incident(severity=Severity.SEV2))

    warning = blocks[1]
    assert warning["type"] == "section"
    assert warning["text"]["text"] == ":rotating_light: *Severity / Gravité: SEV-2*"


def test_the_severity_line_takes_the_first_languages_punctuation() -> None:
    blocks = _render(_incident(severity=Severity.SEV2), ("fr-FR", "en-US"))

    assert blocks[1]["text"]["text"] == ":rotating_light: *Gravité / Severity : SEV-2*"


def test_an_unrated_incident_has_no_severity_section() -> None:
    assert "SEV-" not in _all_text(_render(_incident()))


def test_status_and_only_the_set_roles_show_with_labels_in_every_language() -> None:
    blocks = _render(_incident(status=IncidentStatus.IN_PROGRESS, operations_lead="U0OPS"))

    [fields] = [block["fields"] for block in blocks if "fields" in block]
    assert [field["text"] for field in fields] == [
        "*Status / Statut*\nIn Progress",
        "*Incident Commander / Commandant d'incident*\n<@U0DECLARER>",
        "*Operations Lead / Responsable des opérations*\n<@U0OPS>",
    ]


def test_labels_follow_the_conversation_language_order() -> None:
    blocks = _render(_incident(), ("fr-FR", "en-US"))

    [fields] = [block["fields"] for block in blocks if "fields" in block]
    assert fields[0]["text"] == "*Statut / Status*\nOpen"


def test_one_language_shows_its_labels_alone() -> None:
    blocks = _render(_incident(), ("en-US",))

    [fields] = [block["fields"] for block in blocks if "fields" in block]
    assert fields[0]["text"] == "*Status*\nOpen"


def _links(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [button for button in _buttons(blocks) if "url" in button]


def test_the_report_and_the_call_are_link_buttons_without_their_urls_in_the_text() -> None:
    blocks = _render(_incident(report=REPORT, video_call=CALL))

    links = _links(blocks)
    assert [(button["action_id"], button["url"]) for button in links] == [
        (CARD_MEET_ACTION_ID, CALL.url),
        (CARD_REPORT_ACTION_ID, REPORT.url),
    ]
    assert all(" / " in button["text"]["text"] for button in links)
    assert REPORT.url not in _all_text(blocks)
    assert CALL.url not in _all_text(blocks)


def test_without_a_report_or_call_there_are_no_link_buttons() -> None:
    assert _links(_render(_incident())) == []


def test_an_open_card_follows_its_links_with_roles_status_severity_and_details() -> None:
    blocks = _render(_incident(report=REPORT, video_call=CALL))

    assert [button["action_id"] for button in _buttons(blocks)] == [
        CARD_MEET_ACTION_ID,
        CARD_REPORT_ACTION_ID,
        CARD_ROLES_ACTION_ID,
        CARD_STATUS_ACTION_ID,
        CARD_SEVERITY_ACTION_ID,
        CARD_DETAILS_ACTION_ID,
    ]


def test_the_control_buttons_carry_the_incident_id_and_no_url() -> None:
    controls = [button for button in _buttons(_render(_incident())) if "url" not in button]

    assert [button["value"] for button in controls] == ["inc-1"] * 4


def test_no_card_button_is_styled() -> None:
    """Slack keeps primary for one confirming action per set; none of these confirms anything."""
    blocks = _render(_incident(report=REPORT, video_call=CALL))

    assert all("style" not in button for button in _buttons(blocks))


def test_the_control_labels_carry_every_language_in_order() -> None:
    labels = [button["text"]["text"] for button in _buttons(_render(_incident()))]

    assert labels == ["Roles / Rôles", "Status / Statut", "Severity / Gravité", "Details / Détails"]


def test_the_control_labels_follow_a_french_first_conversation() -> None:
    labels = [button["text"]["text"] for button in _buttons(_render(_incident(), ("fr-FR", "en-US")))]

    assert labels == ["Rôles / Roles", "Statut / Status", "Gravité / Severity", "Détails / Details"]


def test_an_unrated_incident_still_offers_the_severity_button() -> None:
    action_ids = [button["action_id"] for button in _buttons(_render(_incident()))]

    assert CARD_SEVERITY_ACTION_ID in action_ids


def test_a_closed_card_keeps_its_links_and_details_only() -> None:
    blocks = _render(_incident(status=IncidentStatus.CLOSED, report=REPORT, video_call=CALL))

    assert [button["action_id"] for button in _buttons(blocks)] == [
        CARD_MEET_ACTION_ID,
        CARD_REPORT_ACTION_ID,
        CARD_DETAILS_ACTION_ID,
    ]


def test_a_linked_source_alert_shows_its_link_once() -> None:
    blocks = _render(_incident(source_alert=ALERT))

    text = _all_text(blocks)
    assert text.count(str(ALERT.url)) == 1
    assert "Source alert" in text and "Alerte d'origine" in text


def test_an_unlinked_source_alert_names_its_channel() -> None:
    blocks = _render(_incident(source_alert=MessageReference(ALERT.system, ALERT.tenant, "C0ALERTS", ALERT.message_id)))

    assert "<#C0ALERTS>" in _all_text(blocks)


def test_the_card_ends_with_a_context_line_pointing_to_help_in_every_language() -> None:
    last = _render(_incident())[-1]

    assert last["type"] == "context"
    lines = "\n".join(element["text"] for element in last["elements"])
    assert lines.count("/sre incident help") == 2


def test_next_steps_and_quick_actions_are_absent() -> None:
    text = _all_text(_render(_incident(severity=Severity.SEV1, report=REPORT, video_call=CALL, source_alert=ALERT)))

    assert "Next Steps" not in text
    assert "Quick Actions" not in text
    assert "/sre incident roles manage" not in text


def test_the_title_people_wrote_appears_once() -> None:
    rendered = SlackCardRenderer().render(IncidentCard.of(_incident(title="Panne de paiements")), BOTH)

    assert _all_text([dict(block) for block in rendered.blocks]).count("Panne de paiements") == 1
    assert rendered.text == "Panne de paiements"


def test_the_worst_case_card_stays_within_slack_limits() -> None:
    incident = _incident(
        title="t" * 400,
        severity=Severity.SEV1,
        operations_lead="U" + "O" * 20,
        communications_lead="U" + "C" * 20,
        policy_lead="U" + "P" * 20,
        postmortem_owner="U" + "M" * 20,
        report=REPORT,
        video_call=CALL,
        source_alert=ALERT,
    )

    blocks = _render(incident)

    assert len(blocks) <= 50
    assert all(len(text) <= 3000 for text in _texts(blocks))
    assert len(blocks[0]["text"]["text"]) <= 150
    assert all(len(field["text"]) <= 2000 for block in blocks for field in block.get("fields", ()))
    assert all(len(block["fields"]) <= 10 for block in blocks if "fields" in block)
    assert all(len(button["text"]["text"]) <= 75 for button in _buttons(blocks))
