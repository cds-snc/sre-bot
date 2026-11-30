"""The reaction listeners: which events do work, and what the reacting user is told.

The listeners are read from the fake registrar and called as Bolt calls them, over an
in-memory record store holding the channel's incident; the providers return the core
in-memory report and a transcript reader answering a canned message. Assertions read
the private notices sent through the registrar's reply interface.
"""

from typing import Any, cast

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.adapters.in_memory import InMemoryIncidentReport
from features.incident.core.api import (
    CapturedMessage,
    ConversationReference,
    MessageReference,
    ReportReference,
    TimelineEntry,
    slack_message_posted_at,
)
from features.incident.core.store import timeline_table
from features.incident.response import plugin, providers
from tests.factories.incident import GOOGLE_TENANT, SLACK_TENANT, SwitchableRecordStore, incident_scopes, seed_legacy_incident
from tests.factories.slack import FakeSlackRegistrar, FakeSlackReply

pytestmark = pytest.mark.unit

CHANNEL_ID = "C0INCIDENT"
USER_ID = "U0REACTOR"
TS = "1760000300.000100"
LINK = "https://cds.slack.com/archives/C0INCIDENT/p1760000300000100"
REPORT = ReportReference(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="D0REPORT")
TENANTS = {WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT}
EVENTS = ["reaction_added", "reaction_removed"]


class _Reader:
    def __init__(self) -> None:
        self.raises: Exception | None = None
        self.reads = 0

    async def read_message(self, conversation: ConversationReference, message_id: str) -> OperationResult[CapturedMessage]:
        link = await self.read_permalink(conversation, message_id)
        posted_at = slack_message_posted_at(message_id)
        assert posted_at is not None and link.data is not None
        reference = MessageReference(
            system=conversation.system,
            tenant=conversation.tenant,
            conversation_id=conversation.vendor_id,
            message_id=message_id,
            url=link.data,
        )
        return OperationResult.success(
            CapturedMessage(author="Jane Doe", text="Rolled back", posted_at=posted_at, reference=reference)
        )

    async def read_permalink(self, conversation: ConversationReference, message_id: str) -> OperationResult[str]:
        self.reads += 1
        if self.raises is not None:
            raise self.raises
        return OperationResult.success(LINK)


class _Report(InMemoryIncidentReport):
    def __init__(self) -> None:
        super().__init__(tenant=GOOGLE_TENANT, folder_id="F0", report_template_id="T0")
        self.seed_sections(REPORT, [])
        self.fails: OperationResult[Any] | None = None

    async def append_timeline_entry(self, report: ReportReference, entry: TimelineEntry) -> OperationResult[None]:
        return self.fails or await super().append_timeline_entry(report, entry)

    async def remove_timeline_entry(self, report: ReportReference, message: MessageReference) -> OperationResult[None]:
        return self.fails or await super().remove_timeline_entry(report, message)


class _Surface:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, languages: tuple[str, ...] | None = None) -> None:
        self.records = SwitchableRecordStore()
        self.seed(report_url="https://docs.google.com/document/d/D0REPORT/edit")
        self.report = _Report()
        self.reader = _Reader()
        self.reply = FakeSlackReply()
        self.acks = 0
        self._events = 0
        monkeypatch.setattr(providers, "incident_report", lambda: self.report)
        monkeypatch.setattr(providers, "incident_transcript_reader", lambda: self.reader)
        self.registrar = FakeSlackRegistrar(
            reply=self.reply, service_scopes=incident_scopes(self.records, tenants=TENANTS, languages=languages)
        )
        plugin.register_slack_commands(cast(SlackCommandRegistrar, self.registrar))

    def seed(self, **attributes: Any) -> None:
        seed_legacy_incident(self.records, CHANNEL_ID, incident_id="inc-1", **attributes)

    def react(self, event_type: str, *, reaction: str = "floppy_disk", user: str | None = USER_ID, **item: Any) -> None:
        self._events += 1
        target = {"type": "message", "channel": CHANNEL_ID, "ts": TS, **item}
        event: dict[str, Any] = {"type": event_type, "reaction": reaction, "item": target}
        if user is not None:
            event["user"] = user

        def ack() -> None:
            self.acks += 1

        listener = cast(Any, self.registrar.events[event_type])
        listener(ack=ack, body={"event_id": f"Ev{self._events}", "event": event})

    def notices(self) -> list[str]:
        calls = self.reply.calls_to("post_ephemeral")
        assert all((call["channel_id"], call["user_id"]) == (CHANNEL_ID, USER_ID) for call in calls)
        return [call["text"] for call in calls]


@pytest.fixture
def surface(monkeypatch: pytest.MonkeyPatch) -> _Surface:
    return _Surface(monkeypatch)


def test_both_reaction_events_are_registered(surface: _Surface) -> None:
    assert set(surface.registrar.events) == set(EVENTS)


def test_a_capture_and_its_removal_change_the_report_and_say_nothing(surface: _Surface) -> None:
    surface.react("reaction_added")
    assert [entry.text for entry in surface.report.timeline_of(REPORT)] == ["Rolled back"]

    surface.react("reaction_removed")

    assert surface.report.timeline_of(REPORT) == ()
    assert surface.notices() == []
    assert surface.acks == 2


@pytest.mark.parametrize("event_type", EVENTS)
@pytest.mark.parametrize(
    "event",
    [{"reaction": "white_check_mark"}, {"type": "file"}, {"channel": None}, {"ts": "not-a-ts"}],
    ids=["another emoji", "not a message", "no channel", "malformed message id"],
)
def test_an_event_of_no_interest_is_acknowledged_and_reads_nothing(
    surface: _Surface, event_type: str, event: dict[str, Any]
) -> None:
    surface.records.go_down()

    surface.react(event_type, **event)

    assert surface.acks == 1
    assert surface.reader.reads == 0 and surface.notices() == []


@pytest.mark.parametrize("event_type", EVENTS)
def test_a_conversation_without_an_incident_is_silent(surface: _Surface, event_type: str) -> None:
    surface.react(event_type, channel="C0GENERAL")

    assert surface.reader.reads == 0 and surface.notices() == []


@pytest.mark.parametrize(
    ("event_type", "failure", "english", "french"),
    [
        ("reaction_added", "404", "I could not save", "Je n'ai pas pu enregistrer"),
        ("reaction_added", ErrorCode.TIMEOUT, "I could not confirm that", "Je n'ai pas pu confirmer l'enregistrement"),
        ("reaction_removed", "404", "I could not remove", "Je n'ai pas pu retirer"),
        ("reaction_removed", ErrorCode.TIMEOUT, "I could not confirm that", "Je n'ai pas pu confirmer le retrait"),
    ],
)
def test_a_report_failure_is_told_privately_in_both_languages_with_the_link(
    surface: _Surface, event_type: str, failure: str, english: str, french: str
) -> None:
    surface.report.fails = OperationResult.transient_error("failed", error_code=failure)

    surface.react(event_type)

    [notice] = surface.notices()
    assert english in notice and french in notice
    assert notice.count(LINK) == 2


@pytest.mark.parametrize("event_type", EVENTS)
def test_an_incident_without_a_report_gets_its_own_text(surface: _Surface, event_type: str) -> None:
    surface.seed()

    surface.react(event_type)

    [notice] = surface.notices()
    assert "has no report" in notice and "n'a pas de rapport" in notice and LINK in notice


@pytest.mark.parametrize("event_type", EVENTS)
def test_a_failed_lookup_claims_nothing_about_the_conversation(surface: _Surface, event_type: str) -> None:
    surface.records.go_down()

    surface.react(event_type)

    [notice] = surface.notices()
    assert "could not check whether this conversation is an incident" in notice
    assert "this message" in notice and "ce message" in notice


@pytest.mark.parametrize("event_type", EVENTS)
@pytest.mark.parametrize("error", [TimeoutError(), ConnectionError("unreachable")])
def test_a_raised_error_still_notifies_then_propagates(surface: _Surface, event_type: str, error: Exception) -> None:
    """The run's outcome is unknown, so the notice says unconfirmed; the error reaches Bolt's error handling."""
    surface.reader.raises = error

    with pytest.raises(type(error)):
        surface.react(event_type)

    [notice] = surface.notices()
    assert "could not confirm" in notice


def test_a_failure_without_a_reacting_user_sends_no_notice(surface: _Surface) -> None:
    surface.records.go_down()

    surface.react("reaction_added", user=None)

    assert surface.notices() == []


def test_a_notice_that_cannot_be_sent_does_not_raise(surface: _Surface) -> None:
    surface.records.go_down()
    surface.reply.result = OperationResult.transient_error("slack is down")

    surface.react("reaction_added")

    assert len(surface.notices()) == 1


def test_the_notice_is_in_the_instance_languages(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = _Surface(monkeypatch, languages=("fr-FR",))
    surface.records.go_down()

    surface.react("reaction_added")

    [notice] = surface.notices()
    assert "ce message" in notice and "this message" not in notice


def test_a_captured_message_is_one_timeline_record(surface: _Surface) -> None:
    surface.react("reaction_added")
    surface.react("reaction_added")

    stored = surface.records.read_all(timeline_table(get_incident_core_settings().timeline_table), max_items=10)
    assert [item["incident_id"] for item in stored.data] == ["inc-1"]
