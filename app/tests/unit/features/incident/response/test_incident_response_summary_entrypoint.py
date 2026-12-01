"""The ``/sre incident summarize`` Slack entry point.

The command runs through the registered handlers over a scope opener naming the Slack
tenant and holding one legacy incident on the channel; the response providers return a transcript reader recording what it was asked and
the AI writing capability's in-memory writer. Replies are read from the real catalogues,
which the directory's conftest loads. Assertions read the reply and what was read and written.
"""

import json
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from capabilities.ai_writing.adapters.in_memory import InMemoryAIWriter
from contracts.operations import OperationResult
from contracts.slack.models import CommandPayload, CommandResponse
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import CapturedMessage, ConversationReference, IncidentTranscriptReader, TranscriptMessage
from features.incident.response import providers
from features.incident.response.entrypoints.slack_summary import register_summary
from features.incident.response.entrypoints.slack_summary_views import to_slack_mrkdwn
from features.incident.response.settings import get_incident_response_settings
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import incident_scopes, seed_legacy_incident, slack_conversation
from tests.factories.slack import FakeSlackRegistrar

pytestmark = pytest.mark.unit

DISCLAIMER = "*This summary is AI-generated and AI can make mistakes, please review for accuracy.*"
STARTED = datetime(2026, 2, 28, 9, 30, tzinfo=UTC)


class _Reader:
    """An ``IncidentTranscriptReader`` that records how its transcript was asked for."""

    def __init__(self) -> None:
        self.messages: tuple[TranscriptMessage, ...] = (TranscriptMessage(author="Ada", text="prod is down"),)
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
        return OperationResult.success(self.messages)

    async def read_message(self, conversation: ConversationReference, message_id: str) -> OperationResult[CapturedMessage]:
        raise NotImplementedError

    async def read_permalink(self, conversation: ConversationReference, message_id: str) -> OperationResult[str]:
        raise NotImplementedError

    async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
        raise NotImplementedError


class _Surface:
    """The registered command over a recording reader and an in-memory writer."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, languages: Sequence[str] | None = None) -> None:
        self.records = InMemoryRecordStore()
        seed_legacy_incident(self.records, "C123", incident_id="inc-1")
        self.reader = _Reader()
        self.writer = InMemoryAIWriter(respond=lambda source, instructions: "the summary body")
        monkeypatch.setattr(providers, "incident_transcript_reader", lambda: self.reader)
        monkeypatch.setattr(providers, "ai_writer", lambda: self.writer)
        registrar = FakeSlackRegistrar(service_scopes=incident_scopes(self.records, languages=languages))
        register_summary(registrar, registrar.service_scopes)
        (self.command,) = registrar.commands

    def make_security_incident(self) -> None:
        seed_legacy_incident(self.records, "C123", incident_id="inc-1", security_incident=True)

    def summarize(
        self, args: dict[str, Any] | None = None, *, channel_id: str = "C123", locale: str = "en-US"
    ) -> CommandResponse:
        payload = CommandPayload(text="", user_id="U9", channel_id=channel_id, user_locale=locale)
        response = self.command["fallback_handler"](payload) if args is None else self.command["handler"](payload, args)
        assert response.ephemeral is True
        return response


@pytest.fixture
def surface(monkeypatch: pytest.MonkeyPatch) -> _Surface:
    return _Surface(monkeypatch)


def test_the_reader_double_satisfies_the_interface() -> None:
    assert isinstance(_Reader(), IncidentTranscriptReader)


def test_the_command_is_registered_under_sre_incident(surface: _Surface) -> None:
    assert (surface.command["parent"], surface.command["command"]) == ("sre.incident", "summarize")
    assert [argument.name for argument in surface.command["arguments"]] == ["--since", "--limit"]


def test_without_arguments_the_channel_is_summarized_from_its_start(surface: _Surface) -> None:
    response = surface.summarize()

    assert "the summary body" in response.message
    (read,) = surface.reader.reads
    assert (read["conversation"], read["since"], read["limit"]) == (slack_conversation("C123"), STARTED, 750)


def test_the_message_is_the_header_the_summary_then_the_bold_disclaimer(surface: _Surface) -> None:
    header, body, disclaimer = surface.summarize().message.split("\n\n")

    assert header.endswith("AI-generated Incident summary")
    assert (body, disclaimer) == ("the summary body", DISCLAIMER)


def test_the_blocks_are_a_header_block_the_summary_then_the_bold_disclaimer(surface: _Surface) -> None:
    """Slack shows a header block bold and larger; the plain message stays as the notification fallback."""
    blocks = surface.summarize().blocks

    assert blocks is not None
    header, *body, disclaimer = blocks
    assert (header["type"], header["text"]["type"]) == ("header", "plain_text")
    assert header["text"]["text"].endswith("AI-generated Incident summary")
    assert [block["text"]["text"] for block in body] == ["the summary body"]
    assert disclaimer == {"type": "section", "text": {"type": "mrkdwn", "text": DISCLAIMER}}


def test_a_long_summary_is_split_under_slacks_section_limit(surface: _Surface) -> None:
    surface.writer = InMemoryAIWriter(respond=lambda source, instructions: "x" * 7000)

    blocks = surface.summarize().blocks

    assert blocks is not None
    assert [len(block["text"]["text"]) for block in blocks[1:-1]] == [3000, 3000, 1000]


def test_the_summary_body_is_normalized_to_slack_mrkdwn(surface: _Surface) -> None:
    surface.writer = InMemoryAIWriter(respond=lambda source, instructions: "## **Key events**\n- \u2022 first\n- second")

    assert "*Key events*\n\u2022 first\n\u2022 second" in surface.summarize().message


def test_the_reply_is_in_the_invokers_language(surface: _Surface) -> None:
    assert "Résumé de l'incident généré par l'IA" in surface.summarize(locale="fr-FR").message


def test_an_empty_history_is_a_notice_without_the_disclaimer(surface: _Surface) -> None:
    surface.reader.messages = ()

    assert surface.summarize().message == "There's nothing to summarize yet in this channel."


def test_a_writer_error_is_the_generic_error_without_the_disclaimer(surface: _Surface) -> None:
    surface.writer = InMemoryAIWriter(result=OperationResult.transient_error("boom", "SERVER_ERROR"))

    response = surface.summarize()

    assert response.message == "❌ Couldn't generate a summary right now. Please try again shortly."
    assert response.blocks is None


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        ("en-US", "Summaries aren't available: AI writing isn't set up for this bot."),
        ("fr-FR", "Les résumés ne sont pas disponibles : la rédaction par IA n'est pas configurée pour ce robot."),
    ],
)
def test_without_ai_writing_the_reply_says_summaries_are_unavailable(surface: _Surface, locale: str, expected: str) -> None:
    surface.writer = InMemoryAIWriter(available=False)

    response = surface.summarize(locale=locale)

    assert (response.message, response.blocks) == (expected, None)
    assert surface.reader.reads == []


def test_the_bounds_and_the_zone_come_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INCIDENT_RESPONSE__SUMMARY_HISTORY_LIMIT", "40")
    monkeypatch.setenv("INCIDENT_RESPONSE__SUMMARY_MAX_OUTPUT_TOKENS", "900")
    monkeypatch.setenv("INCIDENT_CORE__TIME_ZONE", "Asia/Tokyo")
    get_incident_response_settings.cache_clear()
    get_incident_core_settings.cache_clear()
    surface = _Surface(monkeypatch)
    try:
        surface.summarize()
    finally:
        get_incident_response_settings.cache_clear()
        get_incident_core_settings.cache_clear()

    assert surface.reader.reads[0]["limit"] == 40
    (call,) = surface.writer.calls
    assert call.max_output_tokens == 900
    assert call.source.splitlines()[0].endswith(" JST")


NOT_AN_INCIDENT = {
    "en-US": "This channel is not an incident channel, so there is nothing to summarize.",
    "fr-FR": "Ce canal n'est pas un canal d'incident; il n'y a donc rien à résumer.",
}
AMBIGUOUS = {
    "en-US": "More than one incident uses this channel, so I can't tell which one to summarize.",
    "fr-FR": "Plusieurs incidents utilisent ce canal; je ne peux donc pas savoir lequel résumer.",
}
UNREADABLE = {
    "en-US": "This incident's record can't be read, so it was not summarized.",
    "fr-FR": "Le dossier de cet incident est illisible; il n'a donc pas été résumé.",
}
LOOKUP_FAILED = {
    "en-US": "The incidents database is temporarily unavailable. Please try again later.",
    "fr-FR": "La base de données des incidents est temporairement indisponible. Veuillez réessayer plus tard.",
}
CONFIRM = {
    "en-US": (
        "This is a security incident. Summarizing it sends the incident channel's messages to the AI model. "
        "To continue, press Summarize anyway."
    ),
    "fr-FR": (
        "Cet incident est un incident de sécurité. Le résumer envoie les messages du canal de l'incident au modèle d'IA. "
        "Pour continuer, appuyez sur Résumer quand même."
    ),
}


@pytest.mark.parametrize("locale", ["en-US", "fr-FR"])
@pytest.mark.parametrize("channel_id", ["C0OTHER", ""], ids=["another-channel", "no-channel"])
def test_outside_an_incident_channel_it_says_so_and_reads_nothing(surface: _Surface, channel_id: str, locale: str) -> None:
    response = surface.summarize(channel_id=channel_id, locale=locale)

    assert (response.message, response.blocks) == (NOT_AN_INCIDENT[locale], None)
    assert (surface.reader.reads, surface.writer.calls) == ([], [])


@pytest.mark.parametrize("locale", ["en-US", "fr-FR"])
def test_a_channel_of_several_incidents_is_refused(surface: _Surface, locale: str) -> None:
    seed_legacy_incident(surface.records, "C123", incident_id="inc-2")

    assert surface.summarize(locale=locale).message == AMBIGUOUS[locale]
    assert surface.reader.reads == []


@pytest.mark.parametrize("locale", ["en-US", "fr-FR"])
def test_an_unreadable_record_is_refused(surface: _Surface, locale: str) -> None:
    seed_legacy_incident(surface.records, "C123", incident_id="inc-1", status="no such status")

    assert surface.summarize(locale=locale).message == UNREADABLE[locale]
    assert surface.reader.reads == []


@pytest.mark.parametrize("locale", ["en-US", "fr-FR"])
def test_a_failed_lookup_says_the_database_is_unavailable(
    surface: _Surface, monkeypatch: pytest.MonkeyPatch, locale: str
) -> None:
    monkeypatch.setattr(
        surface.records, "query", lambda *args, **kwargs: OperationResult.transient_error("throttled", "THROTTLED")
    )

    assert surface.summarize(locale=locale).message == LOOKUP_FAILED[locale]
    assert surface.reader.reads == []


@pytest.mark.parametrize(("locale", "label"), [("en-US", "Summarize anyway"), ("fr-FR", "Résumer quand même")])
def test_a_security_incident_is_refused_with_the_confirmation_button(surface: _Surface, locale: str, label: str) -> None:
    surface.make_security_incident()

    response = surface.summarize({"--since": "2h", "--limit": "100"}, locale=locale)

    assert response.message == CONFIRM[locale]
    assert (surface.reader.reads, surface.writer.calls) == ([], [])
    assert response.blocks is not None
    section, actions = response.blocks
    assert section == {"type": "section", "text": {"type": "mrkdwn", "text": CONFIRM[locale]}}
    (button,) = actions["elements"]
    assert (button["action_id"], button["text"]["text"]) == ("incident.response.summarize_confirm", label)
    assert json.loads(button["value"]) == {"since": 7200, "limit": 100, "locale": locale}


@pytest.mark.parametrize(
    ("locale", "start"),
    [
        ("en-US", "I can't tell whether this is a security incident."),
        ("fr-FR", "Je ne peux pas savoir si cet incident est un incident de sécurité."),
    ],
)
def test_an_unreadable_flag_is_refused_with_its_own_wording_and_the_same_button(
    surface: _Surface, monkeypatch: pytest.MonkeyPatch, locale: str, start: str
) -> None:
    monkeypatch.setattr(surface.records, "get", lambda *args, **kwargs: OperationResult.transient_error("throttled", "THROTTLED"))

    response = surface.summarize(locale=locale)

    assert response.message.startswith(start)
    assert response.blocks is not None
    (button,) = response.blocks[1]["elements"]
    assert button["action_id"] == "incident.response.summarize_confirm"
    assert (surface.reader.reads, surface.writer.calls) == ([], [])


SECURITY_OFF = {
    "en-US": (
        "This incident is, or may be, a security incident, and AI isn't used for security incidents here, "
        "so it was not summarized."
    ),
    "fr-FR": (
        "Cet incident est, ou pourrait être, un incident de sécurité, et l'IA n'est pas utilisée ici pour les incidents "
        "de sécurité; il n'a donc pas été résumé."
    ),
}


@pytest.fixture
def switched_off(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The organisation's AI rule is off; the process settings are rebuilt before and after."""
    monkeypatch.setenv("INCIDENT_CORE__SECURITY_INCIDENT_AI", "off")
    get_incident_core_settings.cache_clear()
    yield
    get_incident_core_settings.cache_clear()


@pytest.mark.usefixtures("switched_off")
@pytest.mark.parametrize("locale", ["en-US", "fr-FR"])
@pytest.mark.parametrize("flag", ["security-incident", "unreadable"])
def test_switched_off_it_is_refused_with_no_button(
    surface: _Surface, monkeypatch: pytest.MonkeyPatch, flag: str, locale: str
) -> None:
    surface.make_security_incident()
    if flag == "unreadable":
        monkeypatch.setattr(
            surface.records, "get", lambda *args, **kwargs: OperationResult.transient_error("throttled", "THROTTLED")
        )

    response = surface.summarize(locale=locale)

    assert (response.message, response.blocks) == (SECURITY_OFF[locale], None)
    assert (surface.reader.reads, surface.writer.calls) == ([], [])


@pytest.mark.usefixtures("switched_off")
def test_switched_off_without_a_named_locale_it_says_so_in_each_reply_language(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = _Surface(monkeypatch, languages=("fr-FR", "en-US"))
    surface.make_security_incident()

    assert surface.summarize(locale="").message == f"{SECURITY_OFF['fr-FR']}\n{SECURITY_OFF['en-US']}"


@pytest.mark.usefixtures("switched_off")
def test_switched_off_an_incident_that_is_not_a_security_incident_is_summarized(surface: _Surface) -> None:
    assert "the summary body" in surface.summarize().message


def test_a_button_without_arguments_carries_only_the_locale(surface: _Surface) -> None:
    surface.make_security_incident()

    response = surface.summarize()

    assert response.blocks is not None
    assert json.loads(response.blocks[1]["elements"][0]["value"]) == {"since": None, "limit": None, "locale": "en-US"}


@pytest.mark.parametrize("limit", ["9" * 3000, "-" + "9" * 3000])
def test_whatever_is_typed_the_button_value_stays_within_slacks_limit(surface: _Surface, limit: str) -> None:
    """Slack refuses a value over 2000 characters, so an endless number must not reach the button."""
    surface.make_security_incident()

    response = surface.summarize({"--since": "9" * 3000, "--limit": limit})

    assert response.blocks is not None
    assert len(response.blocks[1]["elements"][0]["value"]) < 200


def test_a_since_longer_than_any_calendar_summarizes_from_the_start(surface: _Surface) -> None:
    surface.summarize({"--since": "999999999d"})

    assert surface.reader.reads[0]["since"] == STARTED


class TestWithoutANamedLocale:
    """A request naming no locale is answered in the instance's languages, French first here."""

    @pytest.fixture
    def both(self, monkeypatch: pytest.MonkeyPatch) -> _Surface:
        return _Surface(monkeypatch, languages=("fr-FR", "en-US"))

    def test_a_refusal_is_one_line_per_language(self, both: _Surface) -> None:
        response = both.summarize(channel_id="C0OTHER", locale="")

        assert response.message == f"{NOT_AN_INCIDENT['fr-FR']}\n{NOT_AN_INCIDENT['en-US']}"

    def test_the_confirmation_is_one_line_per_language_and_one_button(self, both: _Surface) -> None:
        both.make_security_incident()

        response = both.summarize(locale="")

        assert response.message == f"{CONFIRM['fr-FR']}\n{CONFIRM['en-US']}"
        assert response.blocks is not None
        (button,) = response.blocks[1]["elements"]
        assert button["text"]["text"] == "Résumer quand même | Summarize anyway"

    def test_the_summary_appears_once_between_the_bots_own_lines(self, both: _Surface) -> None:
        response = both.summarize(locale="")

        header, body, disclaimer = response.message.split("\n\n")
        assert header.splitlines() == ["🧾 Résumé de l'incident généré par l'IA", "🧾 AI-generated Incident summary"]
        assert body == "the summary body"
        assert disclaimer.splitlines()[1] == DISCLAIMER
        assert len(disclaimer.splitlines()) == 2
        assert response.blocks is not None
        assert [block["type"] for block in response.blocks] == ["header", "header", "section", "section"]


@pytest.mark.parametrize(("raw", "expected"), [(25, 25), ("30", 30), ("bad", 750), (9999, 1000)])
def test_the_limit_is_read_or_defaulted_and_capped(surface: _Surface, raw: Any, expected: int) -> None:
    surface.summarize({"--limit": raw})

    assert surface.reader.reads[0]["limit"] == expected


@pytest.mark.parametrize(("raw", "seconds"), [("30m", 1800), ("2h", 7200), ("1d", 86400), ("3", 10800), (" 2H ", 7200)])
def test_since_is_a_look_back_from_now_a_bare_number_being_hours(surface: _Surface, raw: str, seconds: int) -> None:
    before = datetime.now(UTC)
    surface.summarize({"--since": raw})

    looked_back = surface.reader.reads[0]["since"] + timedelta(seconds=seconds)
    assert before <= looked_back <= datetime.now(UTC)


@pytest.mark.parametrize("raw", [None, "", "abc", "0h", "-5"])
def test_an_unusable_since_summarizes_from_the_start(surface: _Surface, raw: str | None) -> None:
    surface.summarize({"--since": raw})

    assert surface.reader.reads[0]["since"] == STARTED


class TestToSlackMrkdwn:
    def test_converts_double_asterisk_bold_to_single(self):
        assert to_slack_mrkdwn("**Key events**") == "*Key events*"

    def test_converts_double_underscore_bold_to_single(self):
        assert to_slack_mrkdwn("__Key events__") == "*Key events*"

    def test_markdown_heading_becomes_bold_line(self):
        assert to_slack_mrkdwn("### Key events") == "*Key events*"

    def test_heading_with_bold_markers_is_not_doubled(self):
        assert to_slack_mrkdwn("## **Key events**") == "*Key events*"

    def test_collapses_double_bullets(self):
        assert to_slack_mrkdwn("\u2022 \u2022 item") == "\u2022 item"

    def test_dash_bullet_becomes_slack_bullet(self):
        assert to_slack_mrkdwn("- item") == "\u2022 item"

    def test_mixed_dash_and_bullet_markers_collapse(self):
        assert to_slack_mrkdwn("- \u2022 item") == "\u2022 item"

    def test_asterisk_bullet_becomes_slack_bullet(self):
        # A Markdown "* item" line is a bullet; the asterisk is followed by whitespace.
        assert to_slack_mrkdwn("* item") == "\u2022 item"

    def test_asterisk_bullet_keeps_bold_text_inside_the_item(self):
        assert to_slack_mrkdwn("* **Next step**: roll back") == "\u2022 *Next step*: roll back"

    def test_bold_title_line_is_preserved_not_treated_as_bullet(self):
        # A standalone *bold* title must not be mistaken for a bullet marker.
        assert to_slack_mrkdwn("*Key events*") == "*Key events*"

    def test_plain_text_is_unchanged(self):
        assert to_slack_mrkdwn("just a sentence") == "just a sentence"

    def test_multiline_document_is_normalized(self):
        raw = "## **Key events**\n- \u2022 first thing\n- second thing"
        expected = "*Key events*\n\u2022 first thing\n\u2022 second thing"
        assert to_slack_mrkdwn(raw) == expected
