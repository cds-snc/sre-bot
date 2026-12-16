"""The declare's provider builders: the ports over the scope's stores, the counter and the event sink.

The core providers the builder reads are replaced by in-memory fakes; the record and
claims stores are in-memory. Assertions are on what the declare will run through: the
chat surface exists exactly when Slack is configured, under its tenant and with the
scope's language policy, the card projector exists exactly when ``card_enabled`` is
on and the caller renders cards (settings built from keyword arguments, so no
deployment file is read), and the Sentinel event sink sends the legacy envelope with
the ids-only message.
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


def test_with_slack_configured_the_ports_carry_a_chat_surface_under_its_tenant_and_languages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conversations = InMemoryIncidentConversation(tenant=SLACK_TENANT)
    monkeypatch.setattr(providers, "incident_conversation", lambda: conversations)
    systems = FakeConfiguredSystems({WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT})

    ports = providers.declare_ports(InMemoryRecordStore(), CLAIMS, systems, LANGUAGES)

    assert ports.chat is not None
    assert (ports.chat.conversations, ports.chat.tenant, ports.chat.languages) == (conversations, SLACK_TENANT, LANGUAGES)


def test_without_slack_the_ports_have_no_chat_surface() -> None:
    systems = FakeConfiguredSystems({WorkplaceSystem.GOOGLE: GOOGLE_TENANT})

    assert providers.declare_ports(InMemoryRecordStore(), CLAIMS, systems, LANGUAGES).chat is None


class Renderer:
    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        return RenderedCard(text=card.title, blocks=())


def _slack(monkeypatch: pytest.MonkeyPatch, settings: IncidentResponseSettings) -> FakeConfiguredSystems:
    monkeypatch.setattr(providers, "incident_conversation", lambda: InMemoryIncidentConversation(tenant=SLACK_TENANT))
    monkeypatch.setattr(providers, "get_incident_response_settings", lambda: settings)
    return FakeConfiguredSystems({WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT})


def test_with_the_card_enabled_the_ports_carry_a_card_projector_bounded_by_the_lookup_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    renderer = Renderer()
    systems = _slack(monkeypatch, IncidentResponseSettings(card_enabled=True, card_lookup_messages=20))

    ports = providers.declare_ports(InMemoryRecordStore(), CLAIMS, systems, LANGUAGES, card_renderer=renderer)

    assert ports.cards is not None
    assert ports.chat is not None
    assert (ports.cards.renderer, ports.cards.languages, ports.cards.lookup_messages) == (renderer, LANGUAGES, 20)
    assert ports.cards.conversations is ports.chat.conversations


def test_with_the_card_off_the_ports_carry_no_card_projector(monkeypatch: pytest.MonkeyPatch) -> None:
    systems = _slack(monkeypatch, IncidentResponseSettings(card_enabled=False))

    assert providers.declare_ports(InMemoryRecordStore(), CLAIMS, systems, LANGUAGES, card_renderer=Renderer()).cards is None


def test_without_a_renderer_the_ports_carry_no_card_projector(monkeypatch: pytest.MonkeyPatch) -> None:
    systems = _slack(monkeypatch, IncidentResponseSettings(card_enabled=True))

    assert providers.declare_ports(InMemoryRecordStore(), CLAIMS, systems, LANGUAGES).cards is None


def test_the_card_is_off_by_default() -> None:
    assert IncidentResponseSettings.model_fields["card_enabled"].default is False


def test_the_counter_and_the_sink() -> None:
    assert isinstance(providers.alert_acknowledgements(InMemoryRecordStore()), RecordStoreAlertAcknowledgements)
    assert isinstance(providers.response_event_sink(), SentinelResponseEventSink)


async def test_the_sentinel_sink_sends_the_legacy_envelope_with_the_ids_only(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    monkeypatch.setattr(sentinel_client, "send_event", lambda payload: sent.append(payload) or True)

    await SentinelResponseEventSink().send("incident_called", {"user_id": "U0", "view_id": "V0"})

    assert sent == [{"event": "incident_called", "message": {"user_id": "U0", "view_id": "V0"}}]
