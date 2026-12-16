"""The incident card's Roles, Status, Severity and Details / Détails buttons.

Each button opens an existing modal on the card's incident in the clicker's language: Roles
the roles modal, Status and Severity that field's update modal, Details / Détails the
incident information modal. A click payload names no language, so the clicker's language
comes from the reply interface's per-user lookup (``FakeSlackReply.user_locales``), matched by
the instance's language policy; a failed lookup falls back to the instance's first language.

The handlers run over a scope opener resolving an in-memory record store seeded with one
legacy incident on the card's channel (Slack and Google configured); the response providers
return the core in-memory fakes. A click is the ``block_actions`` body Slack sends for a
button on a channel message. Assertions read the views the fake reply opened (their callback
id and private metadata, which carry the modal's language, channel and field) and the private
lines it posted, compared with the real catalogues the directory's conftest loads.

Authorization: the same checks as the commands, since the buttons resolve the incident from
the channel through the same lookup; a channel whose incident is not the card's is refused.
"""

import json
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr

from contracts.operations import OperationResult
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.adapters.in_memory import InMemoryLegacyRolesReader
from features.incident.core.api import ReportReference
from features.incident.core.api import translate as t
from features.incident.response import providers
from features.incident.response.entrypoints.slack_card import (
    CARD_DETAILS_ACTION_ID,
    CARD_ROLES_ACTION_ID,
    CARD_SEVERITY_ACTION_ID,
    CARD_STATUS_ACTION_ID,
)
from features.incident.response.entrypoints.slack_card_actions import register_card_actions
from features.incident.response.entrypoints.slack_roles import ROLES_CALLBACK_ID
from features.incident.response.entrypoints.slack_show_views import FIELD_CALLBACK_ID, SHOW_CALLBACK_ID
from integrations.slack.formatter import SlackBlockKitFormatter
from integrations.slack.provider import SlackPlatformProvider
from server.plugins.slack_registrar import PluginSlackRegistrar
from tests.factories.incident import (
    GOOGLE_TENANT,
    SLACK_TENANT,
    SwitchableRecordStore,
    incident_scopes,
    seed_legacy_incident,
)
from tests.factories.slack import FakeSlackRegistrar, FakeSlackReply

pytestmark = pytest.mark.unit

CHANNEL_ID = "C0INCIDENT"
CHANNEL_NAME = "incident-checkout-outage"
CLICKER = "U0CLICKER"
FRENCH_CLICKER = "U0FRANCOPHONE"
REPORT_URL = "https://docs.google.com/document/d/D0REPORT/edit"
REPORT = ReportReference(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="D0REPORT")
TENANTS = {WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT}
CONTROL_IDS = (CARD_ROLES_ACTION_ID, CARD_STATUS_ACTION_ID, CARD_SEVERITY_ACTION_ID, CARD_DETAILS_ACTION_ID)


class _Card:
    """The card's channel and incident, the fake reply and the registered button listeners."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, seeded: bool = True) -> None:
        self.records = SwitchableRecordStore()
        if seeded:
            seed_legacy_incident(
                self.records, CHANNEL_ID, incident_id="inc-1", report_url=REPORT_URL, name="Checkout outage", severity="sev-2"
            )
        legacy = InMemoryLegacyRolesReader()
        legacy.seed(REPORT, {IncidentRole.INCIDENT_COMMANDER: "U0IC"})
        monkeypatch.setattr(providers, "legacy_roles_reader", lambda: legacy)
        self.reply = FakeSlackReply(user_locales={FRENCH_CLICKER: "fr-CA", CLICKER: "en-US"})
        self.registrar = FakeSlackRegistrar(reply=self.reply)
        register_card_actions(self.registrar, incident_scopes(self.records, tenants=TENANTS))

    def click(self, action_id: str, *, user_id: str = CLICKER, incident_id: str = "inc-1") -> list[str]:
        """Press ``action_id`` on the card in the incident's channel; return the ack calls."""
        acks: list[str] = []
        body = {
            "type": "block_actions",
            "trigger_id": "T0CLICK",
            "user": {"id": user_id},
            "channel": {"id": CHANNEL_ID, "name": CHANNEL_NAME},
            "container": {"type": "message", "channel_id": CHANNEL_ID, "message_ts": "1700000000.000200"},
            "actions": [{"action_id": action_id, "value": incident_id, "type": "button"}],
        }
        self.registrar.block_actions[action_id](ack=lambda *_, **__: acks.append("ack"), body=body)
        return acks

    def opened(self) -> dict[str, Any]:
        [call] = self.reply.calls_to("open_view")
        view: dict[str, Any] = call["view"]
        return view

    def metadata(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(self.opened()["private_metadata"])
        return loaded

    def private_lines(self) -> list[str]:
        return [call["text"] for call in self.reply.calls_to("post_ephemeral")]


def test_each_control_button_is_registered_under_the_plugins_card_prefix() -> None:
    registrar = FakeSlackRegistrar()

    register_card_actions(registrar, incident_scopes())

    assert sorted(registrar.block_actions) == sorted(CONTROL_IDS)
    assert all(action_id.startswith("incident.response.card.") for action_id in registrar.block_actions)


def test_registering_the_card_buttons_twice_aborts_boot() -> None:
    settings = SimpleNamespace(app_token=SecretStr("xapp-test"), bot_token=SecretStr("xoxb-test"))
    provider = SlackPlatformProvider(settings=settings, formatter=SlackBlockKitFormatter())
    registrar = PluginSlackRegistrar(provider, "incident.response")
    register_card_actions(registrar, incident_scopes())

    with pytest.raises(ValueError):
        register_card_actions(registrar, incident_scopes())


@pytest.mark.parametrize("action_id", CONTROL_IDS)
def test_a_press_is_acknowledged_once(monkeypatch: pytest.MonkeyPatch, action_id: str) -> None:
    card = _Card(monkeypatch)

    assert card.click(action_id) == ["ack"]


def test_details_opens_the_information_modal_in_the_clickers_language(monkeypatch: pytest.MonkeyPatch) -> None:
    card = _Card(monkeypatch)

    card.click(CARD_DETAILS_ACTION_ID, user_id=FRENCH_CLICKER)

    assert card.opened()["callback_id"] == SHOW_CALLBACK_ID
    assert card.metadata() == {"channel_id": CHANNEL_ID, "locale": "fr-FR"}
    assert card.reply.calls_to("push_view") == []


def test_a_failed_language_lookup_opens_the_modal_in_the_instances_first_language(monkeypatch: pytest.MonkeyPatch) -> None:
    card = _Card(monkeypatch)

    card.click(CARD_DETAILS_ACTION_ID, user_id="U0UNKNOWN")

    assert card.metadata()["locale"] == "en-US"


@pytest.mark.parametrize(("action_id", "field"), [(CARD_STATUS_ACTION_ID, "status"), (CARD_SEVERITY_ACTION_ID, "severity")])
def test_status_and_severity_open_that_fields_update_modal_on_its_own(
    monkeypatch: pytest.MonkeyPatch, action_id: str, field: str
) -> None:
    card = _Card(monkeypatch)

    card.click(action_id, user_id=FRENCH_CLICKER)

    assert card.opened()["callback_id"] == FIELD_CALLBACK_ID
    assert card.metadata() == {"channel_id": CHANNEL_ID, "locale": "fr-FR", "field": field}
    assert card.reply.calls_to("push_view") == []


def test_roles_opens_the_roles_modal_in_the_clickers_language_named_for_the_channel(monkeypatch: pytest.MonkeyPatch) -> None:
    card = _Card(monkeypatch)

    card.click(CARD_ROLES_ACTION_ID, user_id=FRENCH_CLICKER)

    assert card.opened()["callback_id"] == ROLES_CALLBACK_ID
    assert card.metadata() == {"channel_id": CHANNEL_ID, "channel_name": CHANNEL_NAME, "locale": "fr-FR"}


@pytest.mark.parametrize(
    ("action_id", "domain"),
    [
        (CARD_DETAILS_ACTION_ID, "show"),
        (CARD_STATUS_ACTION_ID, "show"),
        (CARD_SEVERITY_ACTION_ID, "show"),
        (CARD_ROLES_ACTION_ID, "roles"),
    ],
)
def test_a_channel_with_no_incident_is_refused_privately_in_the_clickers_language(
    monkeypatch: pytest.MonkeyPatch, action_id: str, domain: str
) -> None:
    card = _Card(monkeypatch, seeded=False)

    card.click(action_id, user_id=FRENCH_CLICKER)

    key = f"incident_response.{domain}.not_an_incident"
    assert card.reply.calls_to("open_view") == []
    assert card.private_lines() == [t(key, "fr-FR", key)]


@pytest.mark.parametrize(
    ("action_id", "domain"),
    [
        (CARD_DETAILS_ACTION_ID, "show"),
        (CARD_STATUS_ACTION_ID, "show"),
        (CARD_SEVERITY_ACTION_ID, "show"),
        (CARD_ROLES_ACTION_ID, "roles"),
    ],
)
def test_a_card_whose_incident_is_no_longer_the_channels_is_refused(
    monkeypatch: pytest.MonkeyPatch, action_id: str, domain: str
) -> None:
    card = _Card(monkeypatch)

    card.click(action_id, incident_id="inc-elsewhere")

    key = f"incident_response.{domain}.not_an_incident"
    assert card.reply.calls_to("open_view") == []
    assert card.private_lines() == [t(key, "en-US", key)]


def test_a_modal_that_fails_to_open_is_told_privately(monkeypatch: pytest.MonkeyPatch) -> None:
    card = _Card(monkeypatch)
    card.reply.result = OperationResult.permanent_error("expired_trigger_id", error_code="expired_trigger_id")

    card.click(CARD_DETAILS_ACTION_ID, user_id=FRENCH_CLICKER)

    key = "incident_response.show.open_failed"
    assert card.private_lines() == [t(key, "fr-FR", key)]
