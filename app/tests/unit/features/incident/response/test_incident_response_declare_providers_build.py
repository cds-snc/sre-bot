"""The declare's provider builders: the ports over the scope's stores, the counter and the event sink.

The core providers the builder reads are replaced by in-memory fakes; the record and
claims stores are in-memory. Assertions are on what the declare will run through: the
chat surface exists exactly when Slack is configured, under its tenant and with the
scope's language policy and a card projector over the same conversation port, bounded
by the lookup setting (settings built from keyword arguments, so no deployment file is
read), and the Sentinel event sink sends the legacy envelope with the ids-only message.
"""

from typing import Any

import pytest

from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation
from features.incident.response import providers
from features.incident.response.adapters.alert_acknowledgements import RecordStoreAlertAcknowledgements
from features.incident.response.adapters.sentinel import SentinelResponseEventSink
from features.incident.response.service.card import IncidentCard, RenderedCard
from features.incident.response.settings import IncidentResponseSettings
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from infrastructure.records.in_memory import InMemoryRecordStore
from integrations.sentinel import client as sentinel_client
from server.languages.policy import ConfiguredLanguagePolicy
from tests.factories.incident import GOOGLE_TENANT, SLACK_TENANT, FakeConfiguredSystems

pytestmark = pytest.mark.unit

LANGUAGES = ConfiguredLanguagePolicy(shared=("fr-FR", "en-US"), supported=("en-US", "fr-FR"))
CLAIMS = InMemoryConditionalWriteStore(record_ttl_seconds=60, in_progress_ttl_seconds=60)


class Renderer:
    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        return RenderedCard(text=card.title, blocks=())


def _systems(monkeypatch: pytest.MonkeyPatch, settings: IncidentResponseSettings) -> FakeConfiguredSystems:
    monkeypatch.setattr(providers, "get_incident_response_settings", lambda: settings)
    return FakeConfiguredSystems({WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT})


def test_with_slack_configured_the_chat_surface_carries_its_tenant_languages_and_card_projector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conversations = InMemoryIncidentConversation(tenant=SLACK_TENANT)
    monkeypatch.setattr(providers, "incident_conversation", lambda: conversations)
    renderer = Renderer()
    systems = _systems(monkeypatch, IncidentResponseSettings(card_lookup_messages=20))

    ports = providers.declare_ports(InMemoryRecordStore(), CLAIMS, systems, LANGUAGES, card_renderer=renderer)

    assert ports.chat is not None
    assert (ports.chat.conversations, ports.chat.tenant, ports.chat.languages) == (conversations, SLACK_TENANT, LANGUAGES)
    cards = ports.chat.cards
    assert (cards.renderer, cards.languages, cards.lookup_messages) == (renderer, LANGUAGES, 20)
    assert cards.conversations is conversations


def test_without_slack_the_ports_have_no_chat_surface_and_so_no_card() -> None:
    systems = FakeConfiguredSystems({WorkplaceSystem.GOOGLE: GOOGLE_TENANT})

    assert providers.declare_ports(InMemoryRecordStore(), CLAIMS, systems, LANGUAGES, card_renderer=Renderer()).chat is None


def test_the_counter_and_the_sink() -> None:
    assert isinstance(providers.alert_acknowledgements(InMemoryRecordStore()), RecordStoreAlertAcknowledgements)
    assert isinstance(providers.response_event_sink(), SentinelResponseEventSink)


async def test_the_sentinel_sink_sends_the_legacy_envelope_with_the_ids_only(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    monkeypatch.setattr(sentinel_client, "send_event", lambda payload: sent.append(payload) or True)

    await SentinelResponseEventSink().send("incident_called", {"user_id": "U0", "view_id": "V0"})

    assert sent == [{"event": "incident_called", "message": {"user_id": "U0", "view_id": "V0"}}]
