"""The stale notice's ignore button, on new Block Kit notices and on attachment notices already posted.

The listeners are read from the fake registrar and called as Bolt calls them. The
event sink is a recorder. Assertions read the message update sent through the
registrar's reply interface, the presser's reply and the events.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

import pytest

from contracts.operations.result import OperationResult
from contracts.slack.registrar import SlackCommandRegistrar
from features.incident.response import plugin, providers
from tests.factories.incident import incident_scopes
from tests.factories.slack import FakeSlackRegistrar, FakeSlackReply

pytestmark = pytest.mark.unit

CHANNEL_ID = "C0INCIDENT"
USER_ID = "U0PRESSER"
TS = "1700000000.000200"
BLOCK_BODY: dict[str, Any] = {
    "type": "block_actions",
    "actions": [{"action_id": "incident.response.ignore", "value": "ignore"}],
    "channel": {"id": CHANNEL_ID},
    "container": {"message_ts": TS},
    "message": {"ts": TS},
    "user": {"id": USER_ID},
}
ATTACHMENT_BODY: dict[str, Any] = {
    "type": "interactive_message",
    "callback_id": "archive_channel",
    "actions": [{"name": "ignore", "value": "ignore"}],
    "channel": {"id": CHANNEL_ID},
    "message_ts": TS,
    "user": {"id": USER_ID},
}


class _Events:
    def __init__(self) -> None:
        self.ignored: list[tuple[str, str]] = []

    async def send(self, event: str, message: Mapping[str, str]) -> None:
        assert event == "incident_channel_archive_delayed"
        assert set(message) == {"conversation_id", "user_id", "at"}
        assert datetime.fromisoformat(message["at"]).tzinfo is not None
        self.ignored.append((message["conversation_id"], message["user_id"]))


class _Surface:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, languages: tuple[str, ...] | None = None) -> None:
        self.reply = FakeSlackReply()
        self.events = _Events()
        self.calls: list[str] = []
        self.responses: list[str] = []
        monkeypatch.setattr(providers, "response_event_sink", lambda: self.events)
        self.registrar = FakeSlackRegistrar(reply=self.reply, service_scopes=incident_scopes(languages=languages))
        plugin.register_slack_commands(cast(SlackCommandRegistrar, self.registrar))

    def press(self, body: dict[str, Any]) -> None:
        legacy = body["type"] == "interactive_message"
        listener: Any = (
            self.registrar.attachment_actions["incident.response.ignore_attachment"]
            if legacy
            else self.registrar.block_actions["incident.response.ignore"]
        )
        listener(ack=lambda: self.calls.append("ack"), body=body, respond=self.responses.append)


def test_the_button_is_registered_for_new_notices_and_by_its_value_on_posted_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    registrar = _Surface(monkeypatch).registrar

    assert "incident.response.ignore" in registrar.block_actions
    assert registrar.legacy_callback_values == {
        ("archive_channel", "archive"): "incident.response.archive_attachment",
        ("archive_channel", "ignore"): "incident.response.ignore_attachment",
    }
    assert not set(registrar.block_actions) & set(registrar.attachment_actions)


@pytest.mark.parametrize("body", [BLOCK_BODY, ATTACHMENT_BODY], ids=["block", "attachment"])
def test_ignoring_rewrites_the_notice_without_buttons_in_the_instance_languages(
    monkeypatch: pytest.MonkeyPatch, body: dict[str, Any]
) -> None:
    surface = _Surface(monkeypatch)

    surface.press(body)

    [update] = surface.reply.calls_to("update_message")
    assert (update["channel_id"], update["ts"]) == (CHANNEL_ID, TS)
    assert not update.get("blocks")
    assert not update.get("attachments")
    english, french = update["text"].split("\n")
    assert english.startswith(f"<@{USER_ID}> has ignored")
    assert french.startswith(f"<@{USER_ID}> a ignoré")
    assert "14" not in update["text"]
    assert surface.events.ignored == [(CHANNEL_ID, USER_ID)]
    assert (surface.calls, surface.responses) == (["ack"], [])


def test_an_instance_with_one_language_replies_in_it(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = _Surface(monkeypatch, languages=("fr-FR",))

    surface.press(BLOCK_BODY)

    [update] = surface.reply.calls_to("update_message")
    assert update["text"].startswith(f"<@{USER_ID}> a ignoré")
    assert "\n" not in update["text"]


def test_a_notice_that_cannot_be_rewritten_is_told_to_the_presser_and_sends_no_event(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = _Surface(monkeypatch)
    surface.reply.result = OperationResult.permanent_error("message_not_found")

    surface.press(BLOCK_BODY)

    [response] = surface.responses
    assert response.startswith("I could not")
    assert surface.events.ignored == []
