"""The ``/sre incident members`` command and the members modal's submission.

The handlers run over a scope opener resolving an in-memory record store seeded with one legacy
incident on the channel, declared by U0DECLARER and with no role held, so the declarer may change
members. The members switch and People are replaced on the module (the policy enabled, StubPeople
holding the declarer and erin), the audit trail is the in-memory one and the conversation is the
core in-memory one, private. The modal is read from the fake reply's recorded ``open_view`` and
submitted through its own block and action ids; the replies are read from the real catalogues.
Assertions read what the invoker sees, the stored members and the channel's invites.
"""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from contracts.slack.models import CommandPayload
from features.incident.common.settings import get_incident_core_settings
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation
from features.incident.core.api import IncidentMember, MemberSource, build_member_store
from features.incident.response import providers
from features.incident.response.entrypoints.slack_members import (
    MEMBERS_ACTION_ID,
    MEMBERS_BLOCK_ID,
    MEMBERS_CALLBACK_ID,
    handle_members_command,
    handle_members_submission,
    register_members,
)
from features.incident.response.service.members import MemberPolicy
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import SLACK_TENANT, incident_scopes, seed_legacy_incident, slack_conversation
from tests.factories.people import StubPeople
from tests.factories.slack import FakeSlackRegistrar, FakeSlackReply

pytestmark = pytest.mark.unit

CHANNEL_ID = "C0INCIDENT"
DECLARER = "U0DECLARER"
AT = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
POLICY = MemberPolicy(enabled=True, slack_tenant=SLACK_TENANT, change_roles=(IncidentRole.INCIDENT_COMMANDER,), max_added=10)


class _Client:
    """The Bolt web client, recording the private notices the submission posts."""

    def __init__(self) -> None:
        self.ephemerals: list[dict[str, Any]] = []

    def chat_postEphemeral(self, **kwargs: Any) -> dict[str, Any]:  # noqa: N802 -- Slack's method name
        self.ephemerals.append(kwargs)
        return {"ok": True}


class _Surface:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, enabled: bool = True) -> None:
        self.records = InMemoryRecordStore()
        seed_legacy_incident(self.records, CHANNEL_ID, incident_id="inc-1")
        self.people = StubPeople()
        self.dana = self.people.add("dana", DECLARER)
        self.erin = self.people.add("erin", "U0ERIN")
        self.fran = self.people.add("fran", "U0FRAN")
        self.audit = InMemoryAuditTrail()
        self.conversations = InMemoryIncidentConversation(tenant=SLACK_TENANT, private_ids=[CHANNEL_ID])
        self.reply = FakeSlackReply()
        self.client = _Client()
        self.scopes = incident_scopes(self.records)
        self.store = build_member_store(self.records, get_incident_core_settings())
        monkeypatch.setattr(providers, "incident_conversation", lambda: self.conversations)
        monkeypatch.setattr(providers, "member_policy", lambda tenant: replace(POLICY, enabled=enabled, slack_tenant=tenant))
        monkeypatch.setattr(providers, "people", lambda services: self.people)
        monkeypatch.setattr(providers, "audit_trail", lambda services: self.audit)

    def open(self, user_id: str = DECLARER) -> Any:
        payload = CommandPayload(
            text="",
            user_id=user_id,
            channel_id=CHANNEL_ID,
            user_locale="en-US",
            platform_metadata={"trigger_id": "T0TRIGGER", "channel_name": "incident-2026-12-breach", "team_id": "T0TEAM"},
        )
        return handle_members_command(payload, self.reply, self.scopes)

    def view(self) -> dict[str, Any]:
        [opened] = self.reply.calls_to("open_view")
        view: dict[str, Any] = opened["view"]
        return view

    def submit(self, view: dict[str, Any], selected: list[str], user_id: str = DECLARER) -> None:
        state = {MEMBERS_BLOCK_ID: {MEMBERS_ACTION_ID: {"type": "multi_users_select", "selected_users": selected}}}
        body = {
            "user": {"id": user_id, "team_id": "T0TEAM"},
            "view": {
                "callback_id": view["callback_id"],
                "private_metadata": view["private_metadata"],
                "state": {"values": state},
            },
        }
        handle_members_submission(lambda **_: None, body, self.client, self.scopes)

    def stored(self) -> list[str]:
        return [member.person_id for member in asyncio.run(self.store.list_for_incident("inc-1")).data or ()]

    def notices(self) -> str:
        return "\n".join(notice["text"] for notice in self.client.ephemerals)


@pytest.fixture
def surface(monkeypatch: pytest.MonkeyPatch) -> _Surface:
    return _Surface(monkeypatch)


def _picker(view: dict[str, Any]) -> dict[str, Any] | None:
    return next((block for block in view["blocks"] if block["type"] == "input"), None)


def test_the_command_and_the_modal_submission_are_registered_under_sre_incident() -> None:
    registrar = FakeSlackRegistrar()

    register_members(registrar, incident_scopes())

    [command] = registrar.commands
    assert (command["command"], command["parent"]) == ("members", "sre.incident")
    assert MEMBERS_CALLBACK_ID in registrar.view_submissions


def test_switched_off_the_command_answers_privately_and_opens_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = _Surface(monkeypatch, enabled=False)

    response = surface.open()

    assert response.ephemeral and "not switched on" in response.message
    assert surface.reply.calls_to("open_view") == []


def test_who_may_change_members_gets_a_picker_preselected_with_the_members_added(surface: _Surface) -> None:
    """The declarer may, since nobody commands; erin, added earlier, is preselected; the role lines name the declarer."""
    asyncio.run(surface.store.add(IncidentMember("inc-1", surface.erin.id, MemberSource.ADDED, surface.dana.id, AT)))

    surface.open()

    view = surface.view()
    picker = _picker(view)
    assert picker is not None and picker["element"]["type"] == "multi_users_select"
    assert picker["element"]["initial_users"] == ["U0ERIN"]
    assert picker["element"]["max_selected_items"] == 10
    assert view["submit"]["text"] == "Save members"
    assert any("<@U0DECLARER>" in block.get("text", {}).get("text", "") for block in view["blocks"])
    assert json.loads(view["private_metadata"])["shown"] == ["U0ERIN"]


def test_anyone_else_sees_the_members_without_a_picker_or_a_submit_button(surface: _Surface) -> None:
    surface.open("U0ERIN")

    view = surface.view()
    assert _picker(view) is None
    assert "submit" not in view
    assert any(block["type"] == "context" for block in view["blocks"])


def test_a_submission_adds_the_people_picked_and_invites_them_to_the_private_channel(surface: _Surface) -> None:
    surface.open()

    surface.submit(surface.view(), ["U0ERIN"])

    assert surface.stored() == [surface.erin.id]
    assert surface.conversations.invited_to(slack_conversation(CHANNEL_ID)) == ("U0ERIN",)
    assert surface.notices() == ""
    assert [event.action for event in surface.audit.events] == ["incident.member.add"]


def test_a_submission_changes_only_what_this_person_changed(surface: _Surface) -> None:
    """Fran was added after this modal opened: removing erin leaves fran in place."""
    asyncio.run(surface.store.add(IncidentMember("inc-1", surface.erin.id, MemberSource.ADDED, surface.dana.id, AT)))
    surface.open()
    asyncio.run(surface.store.add(IncidentMember("inc-1", surface.fran.id, MemberSource.ADDED, surface.dana.id, AT)))

    surface.submit(surface.view(), [])

    assert surface.stored() == [surface.fran.id]


def test_a_pick_linked_to_no_person_is_told_privately(surface: _Surface) -> None:
    surface.open()

    surface.submit(surface.view(), ["U0BOT", "U0ERIN"])

    assert surface.stored() == [surface.erin.id]
    assert "<@U0BOT> was not added" in surface.notices()


def test_a_submitter_without_a_member_change_role_is_refused_privately(surface: _Surface) -> None:
    """A view forged or kept open after the roles moved: the service re-checks and changes nothing."""
    surface.open()

    surface.submit(surface.view(), ["U0FRAN"], user_id="U0ERIN")

    assert surface.stored() == []
    assert "Members were not changed" in surface.notices()
