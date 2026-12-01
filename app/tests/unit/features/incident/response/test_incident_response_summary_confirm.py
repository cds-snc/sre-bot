"""The press of "Summarize anyway" on the private refusal of ``/sre incident summarize``.

The listener is read from the fake registrar and called as Bolt calls it, over the
in-memory record store holding one security incident on the channel. ``respond`` is a
recorder: each of its messages must replace the one holding the button. The response
providers return a transcript reader recording its reads and the in-memory AI writer.
"""

import json
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.ai_writing.adapters.in_memory import InMemoryAIWriter
from contracts.operations import OperationResult
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import CapturedMessage, ConversationReference, TranscriptMessage
from features.incident.response import providers
from features.incident.response.entrypoints.slack_summary import register_summary
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import incident_scopes, seed_legacy_incident, slack_conversation
from tests.factories.slack import FakeSlackRegistrar

pytestmark = pytest.mark.unit

ACTION_ID = "incident.response.summarize_confirm"
STARTED = datetime(2026, 2, 28, 9, 30, tzinfo=UTC)
WORKING = {"en-US": "Summarizing…", "fr-FR": "Résumé en cours…"}


class _Reader:
    """An ``IncidentTranscriptReader`` that records how its transcript was asked for."""

    def __init__(self) -> None:
        self.reads: list[dict[str, Any]] = []

    async def conversation_started_at(self, conversation: ConversationReference) -> OperationResult[datetime | None]:
        return OperationResult.success(STARTED)

    async def read_transcript(
        self,
        conversation: ConversationReference,
        *,
        since: datetime,
        limit: int,
        exclude_own_and_system_messages: bool = False,
    ) -> OperationResult[Sequence[TranscriptMessage]]:
        self.reads.append({"conversation": conversation, "since": since, "limit": limit})
        return OperationResult.success((TranscriptMessage(author="Ada", text="credentials leaked"),))

    async def read_message(self, conversation: ConversationReference, message_id: str) -> OperationResult[CapturedMessage]:
        raise NotImplementedError

    async def read_permalink(self, conversation: ConversationReference, message_id: str) -> OperationResult[str]:
        raise NotImplementedError

    async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
        raise NotImplementedError


class _Surface:
    """The registered listener over one security incident, a recording reader and an in-memory writer."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.records = InMemoryRecordStore()
        seed_legacy_incident(self.records, "C123", incident_id="inc-1", security_incident=True)
        self.reader = _Reader()
        self.writer = InMemoryAIWriter(respond=self._write)
        self.events: list[str] = []
        self.responses: list[dict[str, Any]] = []
        monkeypatch.setattr(providers, "incident_transcript_reader", lambda: self.reader)
        monkeypatch.setattr(providers, "ai_writer", lambda: self.writer)
        registrar = FakeSlackRegistrar(service_scopes=incident_scopes(self.records, languages=("fr-FR", "en-US")))
        register_summary(registrar, registrar.service_scopes)
        self.listener = registrar.block_actions[ACTION_ID]

    def _write(self, source: str, instructions: str) -> str:
        self.events.append("model")
        return "the summary body"

    def press(self, value: Any = '{"since": null, "limit": null, "locale": "en-US"}', *, channel_id: str = "C123") -> list[str]:
        """Press the button; return each message's text, in order."""

        def ack() -> None:
            self.events.append("ack")

        def respond(**message: Any) -> None:
            self.events.append("respond")
            self.responses.append(message)

        action = {"action_id": ACTION_ID} | ({} if value is None else {"value": value})
        body = {"type": "block_actions", "actions": [action], "channel": {"id": channel_id}, "user": {"id": "U0PRESSER"}}
        self.listener(ack=ack, body=body, respond=respond)
        assert all(response["replace_original"] is True for response in self.responses)
        assert all(response["response_type"] == "ephemeral" for response in self.responses)
        return [response["text"] for response in self.responses]


@pytest.fixture
def surface(monkeypatch: pytest.MonkeyPatch) -> _Surface:
    return _Surface(monkeypatch)


def test_the_press_acks_shows_it_is_working_then_shows_the_summary(surface: _Surface) -> None:
    working, summary = surface.press()

    assert surface.events == ["ack", "respond", "model", "respond"]
    assert working == WORKING["en-US"]
    assert "the summary body" in summary


def test_no_replacing_message_keeps_the_button(surface: _Surface) -> None:
    """Each message carries its own blocks, so a second press finds nothing to press."""
    surface.press()

    for response in surface.responses:
        assert response["blocks"]
        assert all(block["type"] != "actions" for block in response["blocks"])


def test_the_confirmation_is_logged_with_the_incident_and_the_presser(surface: _Surface) -> None:
    with capture_logs() as logs:
        surface.press()

    assert [log for log in logs if log["event"] == "incident_security_confirmed"] == [
        {
            "event": "incident_security_confirmed",
            "log_level": "info",
            "incident_id": "inc-1",
            "user_id": "U0PRESSER",
            "action": "summarize",
        }
    ]
    assert all("credentials leaked" not in str(value) for log in logs for value in log.values())


def test_the_window_and_the_limit_are_the_commands(surface: _Surface) -> None:
    before = datetime.now(UTC)
    surface.press(json.dumps({"since": 7200, "limit": 100, "locale": "en-US"}))

    (read,) = surface.reader.reads
    assert before <= read["since"] + timedelta(seconds=7200) <= datetime.now(UTC)
    assert (read["limit"], read["conversation"]) == (100, slack_conversation("C123"))


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "not json",
        "[]",
        "null",
        "7",
        "{}",
        '{"since": "2h", "limit": "100"}',
        '{"since": true, "limit": true}',
        '{"since": -5, "limit": 0}',
        '{"since": 1e400, "limit": 1.5}',
        '{"since": 99999999999999999999999, "limit": -1}',
        '{"since": [1], "limit": {"a": 1}}',
    ],
)
def test_an_unreadable_value_falls_back_to_the_whole_incident_and_the_default_limit(surface: _Surface, value: Any) -> None:
    surface.press(value)

    (read,) = surface.reader.reads
    assert (read["since"], read["limit"]) == (STARTED, 750)


def test_an_oversized_limit_is_capped(surface: _Surface) -> None:
    surface.press('{"since": null, "limit": 99999999, "locale": "en-US"}')

    assert surface.reader.reads[0]["limit"] == 1000


def test_a_channel_named_in_the_value_is_ignored(surface: _Surface) -> None:
    """The channel and the user are Slack's own, never the button's."""
    surface.press('{"channel": "C0OTHER", "channel_id": "C0OTHER", "user_id": "U0OTHER", "locale": "en-US"}')

    assert surface.reader.reads[0]["conversation"] == slack_conversation("C123")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ('{"locale": "fr-FR"}', WORKING["fr-FR"]),
        ('{"locale": "en-US"}', WORKING["en-US"]),
        ('{"locale": "de-DE"}', WORKING["fr-FR"]),
        ('{"locale": 7}', f"{WORKING['fr-FR']}\n{WORKING['en-US']}"),
        ("{}", f"{WORKING['fr-FR']}\n{WORKING['en-US']}"),
    ],
    ids=["french", "english", "unsupported", "not-a-locale", "none"],
)
def test_the_replies_are_in_the_commands_language(surface: _Surface, value: str, expected: str) -> None:
    working, _ = surface.press(value)

    assert working == expected


def test_a_channel_that_stopped_being_an_incident_is_refused_and_not_read(surface: _Surface) -> None:
    texts = surface.press(channel_id="C0OTHER")

    assert texts[-1] == "This channel is not an incident channel, so there is nothing to summarize."
    assert (surface.reader.reads, surface.writer.calls) == ([], [])


def test_a_press_without_a_channel_is_refused_and_not_read(surface: _Surface) -> None:
    assert surface.press(channel_id="")[-1] == "This channel is not an incident channel, so there is nothing to summarize."
    assert surface.reader.reads == []


def test_ai_writing_switched_off_since_the_command_says_so(surface: _Surface) -> None:
    surface.writer = InMemoryAIWriter(available=False)

    assert surface.press()[-1] == "Summaries aren't available: AI writing isn't set up for this bot."
    assert surface.reader.reads == []


def test_a_model_failure_replaces_the_working_message_with_the_error(surface: _Surface) -> None:
    surface.writer = InMemoryAIWriter(result=OperationResult.transient_error("boom", "SERVER_ERROR"))

    assert surface.press()[-1] == "❌ Couldn't generate a summary right now. Please try again shortly."


@pytest.fixture
def switched_off(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The organisation's AI rule is off; the process settings are rebuilt before and after."""
    monkeypatch.setenv("INCIDENT_CORE__SECURITY_INCIDENT_AI", "off")
    get_incident_core_settings.cache_clear()
    yield
    get_incident_core_settings.cache_clear()


@pytest.mark.usefixtures("switched_off")
def test_a_button_posted_before_the_switch_is_refused_and_goes(surface: _Surface) -> None:
    """The confirmation no longer answers the refusal; the notice replaces the button and no consent is logged."""
    with capture_logs() as logs:
        texts = surface.press()

    assert texts[-1] == (
        "This incident is, or may be, a security incident, and AI isn't used for security incidents here, "
        "so it was not summarized."
    )
    assert all(block["type"] != "actions" for response in surface.responses for block in response["blocks"])
    assert (surface.reader.reads, surface.writer.calls) == ([], [])
    assert all(log["event"] != "incident_security_confirmed" for log in logs)


@pytest.mark.usefixtures("switched_off")
def test_a_button_posted_before_the_switch_summarizes_an_incident_no_longer_flagged(surface: _Surface) -> None:
    seed_legacy_incident(surface.records, "C123", incident_id="inc-1", security_incident=False)

    assert "the summary body" in surface.press()[-1]
