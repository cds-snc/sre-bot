"""The draft's security confirmation in Slack: the private refusal with its button, and the press of "Draft anyway".

The command and the press run the real service over an in-memory record store
holding one security incident on channel C123, with its report link, under the
default ``confirm`` rule unless a test switches AI off. The postmortem providers
return a transcript reader recording its reads, the in-memory AI writer and an
in-memory report holding no sections, so a run let past the security check reads
the transcript and ends with the unreadable-report notice before any model call:
what reached the service (the limit, the channel) is the reader's record, and the
confirmation is the guard's log. The press listener is read from the fake registrar
and called as Bolt calls it, on the private message the button sits in; ``respond``
is a recorder, and each of its messages must replace the one holding the button.
Presses are claimed in an in-memory conditional-write store the test can reach,
so a press still running elsewhere is a claim taken before the press.
"""

import json
from collections.abc import Iterator, Sequence
from datetime import datetime
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.ai_writing.adapters.in_memory import InMemoryAIWriter
from contracts.coordination import ClaimResult
from contracts.operations import ErrorCode, OperationResult
from contracts.slack.models import CommandPayload
from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.adapters.in_memory import InMemoryIncidentReport
from features.incident.core.api import CapturedMessage, ConversationReference, TranscriptMessage
from features.incident.postmortem import providers
from features.incident.postmortem.entrypoints.slack_draft import draft_confirm_claim_key, handle_draft_command, register
from features.incident.postmortem.entrypoints.slack_draft_views import CONFIRMATION_KEYS, draft_confirm_response
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import GOOGLE_TENANT, SLACK_TENANT, incident_scopes, seed_legacy_incident, slack_conversation
from tests.factories.slack import FakeSlackRegistrar, FakeSlackReply

pytestmark = pytest.mark.unit

ACTION_ID = "incident.postmortem.draft_confirm"
_ASKS = {
    (ErrorCode.SECURITY_CONFIRMATION_REQUIRED, "en-US"): (
        "This is a security incident. Drafting its report sends the incident channel's messages to the AI model. "
        "To continue, press Draft anyway."
    ),
    (ErrorCode.SECURITY_CONFIRMATION_REQUIRED, "fr-FR"): (
        "Cet incident est un incident de sécurité. Rédiger l'ébauche de son rapport envoie les messages du canal "
        "de l'incident au modèle d'IA. Pour continuer, appuyez sur Rédiger quand même."
    ),
    (ErrorCode.SECURITY_FLAG_UNREADABLE, "en-US"): (
        "I can't tell whether this is a security incident. Drafting its report sends the incident channel's "
        "messages to the AI model. To continue, press Draft anyway."
    ),
    (ErrorCode.SECURITY_FLAG_UNREADABLE, "fr-FR"): (
        "Je ne peux pas savoir si cet incident est un incident de sécurité. Rédiger l'ébauche de son rapport "
        "envoie les messages du canal de l'incident au modèle d'IA. Pour continuer, appuyez sur Rédiger quand même."
    ),
}
_BUTTON = {"en-US": "Draft anyway", "fr-FR": "Rédiger quand même"}
_UNREADABLE = "I couldn't read any sections from the incident document."
_OFF = "AI isn't used for security incidents here"
_MESSAGE_TS = "1765800000.000100"


class _Reader:
    """An ``IncidentTranscriptReader`` that records how its transcript was asked for."""

    def __init__(self) -> None:
        self.reads: list[dict[str, Any]] = []

    async def conversation_started_at(self, conversation: ConversationReference) -> OperationResult[datetime | None]:
        return OperationResult.success(None)

    async def read_transcript(
        self,
        conversation: ConversationReference,
        *,
        since: datetime,
        limit: int,
        exclude_own_and_system_messages: bool = False,
    ) -> OperationResult[Sequence[TranscriptMessage]]:
        self.reads.append({"conversation": conversation, "limit": limit})
        return OperationResult.success((TranscriptMessage(author="Ada", text="credentials leaked"),))

    async def read_message(self, conversation: ConversationReference, message_id: str) -> OperationResult[CapturedMessage]:
        raise NotImplementedError

    async def read_permalink(self, conversation: ConversationReference, message_id: str) -> OperationResult[str]:
        raise NotImplementedError

    async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
        raise NotImplementedError


class _Surface:
    """The command and the registered press listener over one security incident, with ``respond`` and ``ack`` recorded."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        records = InMemoryRecordStore()
        seed_legacy_incident(
            records,
            "C123",
            incident_id="inc-1",
            security_incident=True,
            report_url="https://docs.google.com/document/d/DOC1/edit",
        )
        self.reader = _Reader()
        self.writer = InMemoryAIWriter()
        monkeypatch.setattr(providers, "incident_transcript_reader", lambda: self.reader)
        monkeypatch.setattr(providers, "ai_writer", lambda: self.writer)
        monkeypatch.setattr(providers, "incident_report", InMemoryIncidentReport)
        self.claims = InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)
        self.scopes = incident_scopes(
            records,
            tenants={WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT},
            claims_store=self.claims,
        )
        registrar = FakeSlackRegistrar(service_scopes=self.scopes)
        register(registrar)
        self.listener = registrar.block_actions[ACTION_ID]
        self.events: list[str] = []
        self.responses: list[dict[str, Any]] = []

    def command(self, parsed_args: dict[str, Any], locale: str | None = None) -> Any:
        payload = CommandPayload(text="", user_id="U9", channel_id="C123", user_locale=locale)
        return handle_draft_command(payload, parsed_args, FakeSlackReply(), self.scopes)

    def press(self, value: Any = '{"limit": null, "locale": "en-US"}', message_ts: str | None = _MESSAGE_TS) -> list[str]:
        """Press the button in the private message at ``message_ts``; return each message's text, in order."""

        def ack() -> None:
            self.events.append("ack")

        def respond(**message: Any) -> None:
            self.events.append("respond")
            self.responses.append(message)

        action = {"action_id": ACTION_ID} | ({} if value is None else {"value": value})
        container = {"type": "message", "channel_id": "C123", "is_ephemeral": True}
        container |= {} if message_ts is None else {"message_ts": message_ts}
        body = {
            "type": "block_actions",
            "actions": [action],
            "channel": {"id": "C123"},
            "user": {"id": "U0PRESSER"},
            "container": container,
        }
        self.listener(ack=ack, body=body, respond=respond)
        assert all(response["replace_original"] is True for response in self.responses)
        assert all(response["response_type"] == "ephemeral" for response in self.responses)
        return [response["text"] for response in self.responses]


@pytest.fixture
def surface(monkeypatch: pytest.MonkeyPatch) -> _Surface:
    return _Surface(monkeypatch)


@pytest.fixture
def switched_off(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The organisation's AI rule is off; the process settings are rebuilt before and after."""
    monkeypatch.setenv("INCIDENT_CORE__SECURITY_INCIDENT_AI", "off")
    get_incident_core_settings.cache_clear()
    yield
    get_incident_core_settings.cache_clear()


def _button(response: Any) -> dict[str, Any]:
    (button,) = [element for block in response.blocks or [] if block["type"] == "actions" for element in block["elements"]]
    return button


class TestTheRefusal:
    @pytest.mark.parametrize("locale", ["en-US", "fr-FR"])
    def test_it_asks_in_the_responders_language_with_one_button_carrying_the_request(
        self, surface: _Surface, locale: str
    ) -> None:
        response = surface.command({"--limit": 200}, locale)

        assert (response.message, response.ephemeral) == (_ASKS[(ErrorCode.SECURITY_CONFIRMATION_REQUIRED, locale)], True)
        button = _button(response)
        assert (button["action_id"], button["text"]["text"]) == (ACTION_ID, _BUTTON[locale])
        assert json.loads(button["value"]) == {"limit": 200, "locale": locale}
        assert surface.reader.reads == []

    @pytest.mark.parametrize("locale", ["en-US", "fr-FR"])
    def test_an_unreadable_flag_is_asked_about_in_its_own_words(self, locale: str) -> None:
        response = draft_confirm_response(CONFIRMATION_KEYS[ErrorCode.SECURITY_FLAG_UNREADABLE], locale, "{}")

        assert response.message == _ASKS[(ErrorCode.SECURITY_FLAG_UNREADABLE, locale)]
        assert _button(response)["text"]["text"] == _BUTTON[locale]

    def test_an_oversized_limit_is_capped_in_the_buttons_value(self, surface: _Surface) -> None:
        response = surface.command({"--limit": 99999999})

        assert json.loads(_button(response)["value"])["limit"] == 1000

    @pytest.mark.usefixtures("switched_off")
    def test_ai_switched_off_offers_no_button(self, surface: _Surface) -> None:
        response = surface.command({})

        assert not response.blocks
        assert _OFF in response.message


class TestThePress:
    def test_it_acks_shows_it_is_working_then_shows_the_outcome(self, surface: _Surface) -> None:
        working, outcome = surface.press()

        assert surface.events == ["ack", "respond", "respond"]
        assert "drafting the incident report" in working
        assert outcome == _UNREADABLE

    def test_it_drafts_confirmed_for_the_channel_and_the_presser(self, surface: _Surface) -> None:
        with capture_logs() as logs:
            surface.press('{"limit": 200, "locale": "en-US", "channel_id": "C0OTHER", "user_id": "U0OTHER"}')

        assert surface.reader.reads == [{"conversation": slack_conversation("C123"), "limit": 200}]
        assert [log for log in logs if log["event"] == "incident_security_confirmed"] == [
            {
                "event": "incident_security_confirmed",
                "log_level": "info",
                "incident_id": "inc-1",
                "user_id": "U0PRESSER",
                "action": "draft",
            }
        ]
        assert all("credentials leaked" not in str(value) for log in logs for value in log.values())

    def test_no_replacing_message_keeps_the_button(self, surface: _Surface) -> None:
        """Each message carries its own blocks, so a second press finds nothing to press."""
        surface.press()

        for response in surface.responses:
            assert response["blocks"]
            assert all(block["type"] != "actions" for block in response["blocks"])

    def test_a_second_press_of_the_same_message_drafts_nothing_and_leaves_the_first_presss_messages(
        self, surface: _Surface
    ) -> None:
        """A double click, or a retry from another client, arrives as a second press of the same message."""
        surface.press()
        with capture_logs() as logs:
            surface.press()

        assert surface.events == ["ack", "respond", "respond", "ack"]
        assert len(surface.reader.reads) == 1
        assert [log["event"] for log in logs] == ["incident_draft_confirm_already_pressed"]

    def test_a_press_while_the_first_is_still_running_drafts_nothing(self, surface: _Surface) -> None:
        """The first press runs on another instance: its claim on the message is held and not yet completed."""
        held = surface.claims.claim(draft_confirm_claim_key("C123", _MESSAGE_TS))
        assert held.result is ClaimResult.NEW

        assert surface.press() == []
        assert surface.events == ["ack"]
        assert surface.reader.reads == []

    def test_a_press_in_another_message_drafts_again(self, surface: _Surface) -> None:
        """A new refusal, from running the command again, is a new request with its own button."""
        surface.press()
        surface.press(message_ts="1765800099.000200")

        assert len(surface.reader.reads) == 2

    def test_a_press_that_raises_releases_its_claim(self, surface: _Surface, monkeypatch: pytest.MonkeyPatch) -> None:
        """An unhandled error frees the message, so a later press of it drafts."""

        def broken() -> _Reader:
            raise RuntimeError("reader unavailable")

        monkeypatch.setattr(providers, "incident_transcript_reader", broken)
        with pytest.raises(RuntimeError):
            surface.press()

        monkeypatch.setattr(providers, "incident_transcript_reader", lambda: surface.reader)
        surface.press()

        assert len(surface.reader.reads) == 1

    def test_a_press_without_its_message_is_refused(self, surface: _Surface) -> None:
        """Without the message the press cannot be claimed once, so it is not drafted."""
        (outcome,) = surface.press(message_ts=None)

        assert outcome == "❌ Couldn't create the draft document right now. Please try again shortly."
        assert surface.reader.reads == []

    @pytest.mark.usefixtures("switched_off")
    def test_a_press_after_ai_was_switched_off_is_refused(self, surface: _Surface) -> None:
        _, outcome = surface.press()

        assert _OFF in outcome
        assert surface.reader.reads == []
        assert all(block["type"] != "actions" for block in surface.responses[-1]["blocks"])

    @pytest.mark.parametrize(
        "value",
        [None, "", "not json", "[]", "null", "7", "{}", '{"limit": "100"}', '{"limit": true}', '{"limit": 0}', '{"limit": 1.5}'],
    )
    def test_an_unreadable_value_drafts_with_the_default_limit(self, surface: _Surface, value: Any) -> None:
        surface.press(value)

        assert [read["limit"] for read in surface.reader.reads] == [500]

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ('{"locale": "fr-FR"}', "Lecture du canal"),
            ('{"locale": "en-US"}', "Reading this channel"),
            ("{}", "Reading this channel"),
        ],
        ids=["french", "english", "none"],
    )
    def test_the_replies_are_in_the_commands_language(self, surface: _Surface, value: str, expected: str) -> None:
        working, _ = surface.press(value)

        assert expected in working
