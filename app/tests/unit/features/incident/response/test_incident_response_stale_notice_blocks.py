"""The stale notice's words and buttons: the languages, the days, and one action id per button owner."""

from typing import Any, cast

import pytest

from features.incident.response.entrypoints.slack_nudge import stale_notice

pytestmark = pytest.mark.unit


def _buttons(languages: tuple[str, ...], *, schedule: bool = True) -> list[dict[str, Any]]:
    [actions] = [block for block in stale_notice(languages, days=14, schedule=schedule).blocks if block["type"] == "actions"]
    return cast(list[dict[str, Any]], actions["elements"])


def test_the_notice_states_the_days_in_each_language_in_order() -> None:
    notice = stale_notice(("fr-FR", "en-US"), days=21)

    french, english = notice.text.plain_text().split("\n")
    assert "21 jours" in french
    assert "21 days" in english
    section = cast(dict[str, Any], notice.blocks[0])
    assert section["text"] == {"type": "mrkdwn", "text": notice.text.plain_text()}


def test_each_button_carries_the_action_id_of_the_plugin_that_answers_it() -> None:
    assert [(button["action_id"], button["value"]) for button in _buttons(("en-US", "fr-FR"))] == [
        ("incident.response.archive", "archive"),
        ("incident.postmortem.schedule", "schedule_retro"),
        ("incident.response.ignore", "ignore"),
    ]


def test_without_the_schedule_button_the_notice_keeps_archive_and_ignore() -> None:
    assert [button["action_id"] for button in _buttons(("en-US",), schedule=False)] == [
        "incident.response.archive",
        "incident.response.ignore",
    ]


def test_each_label_is_in_every_language_joined_by_a_slash_and_fits_slack_button_limit() -> None:
    labels = [button["text"]["text"] for button in _buttons(("en-US", "fr-FR"))]

    assert labels == ["Archive channel / Canal d'archives", "Schedule Retro / Calendrier rétro", "Ignore / Ignorer"]
    assert [button["text"]["text"] for button in _buttons(("en-US",))] == ["Archive channel", "Schedule Retro", "Ignore"]
    assert all(len(label) <= 75 for label in labels)
