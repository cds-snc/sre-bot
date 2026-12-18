"""Adding and removing an incident's members from Slack (decisions/incident-coordination.md, Members).

Only a holder of a role in member_change_roles, or the declarer when nobody holds one, may change
members, and they must be a person. Each pick resolves to a person first: an unlinked or inactive
pick is refused, a role holder needs no row, one write per change, each audited. In a private
conversation the bot invites who was added and removes who was taken off; a refusal there is
reported and never undoes the change. The incident store, conversation and audit trail are the
in-memory ones, People is StubPeople and the member store runs over InMemoryRecordStore.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, AuditOutcome, AuditSurface
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import slack_actor_reference
from features.incident.common.vocabulary import IncidentRole
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation
from features.incident.core.api import ConversationReference, IncidentMember, MemberSource
from features.incident.core.store import RecordMemberStore, members_table
from features.incident.response.service.members import (
    MemberChangeRequest,
    MemberPolicy,
    PickOutcome,
    PickResult,
    change_members,
)
from features.incident.response.service.status import StageOutcome
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import incident_on, incident_store_with, slack_conversation
from tests.factories.people import SLACK_TENANT, StubPeople, person_id

pytestmark = pytest.mark.unit

AT = datetime(2026, 12, 18, 17, 0, tzinfo=UTC)
CHANNEL = slack_conversation("C0INCIDENT")
POLICY = MemberPolicy(enabled=True, slack_tenant=SLACK_TENANT, change_roles=(IncidentRole.INCIDENT_COMMANDER,), max_added=3)


class RefusingConversation(InMemoryIncidentConversation):
    """A private conversation whose invite Slack refuses."""

    async def invite(self, conversation: ConversationReference, account_ids: Sequence[str]) -> OperationResult[None]:
        return OperationResult.permanent_error("Slack invite failed: restricted_action", ErrorCode.CONVERSATION_NOT_WRITABLE)


class World:
    """One security incident on C0INCIDENT, commanded by U0CMD (alice), with the in-memory collaborators."""

    def __init__(self, *, private: bool = True, commander: str | None = "U0CMD", archived: bool = False) -> None:
        incident = replace(
            incident_on("C0INCIDENT", "inc-1", security_incident=True), declared_by="U0DECLARER", incident_commander=commander
        )
        self.incidents = incident_store_with(incident)
        self.people = StubPeople()
        self.alice = self.people.add("alice", "U0CMD")
        self.erin = self.people.add("erin", "U0ERIN")
        self.store = RecordMemberStore(InMemoryRecordStore(), members_table("members"))
        if archived:
            self.conversations = RefusingConversation(private_ids=["C0INCIDENT"])
        elif private:
            self.conversations = InMemoryIncidentConversation(private_ids=["C0INCIDENT"])
        else:
            self.conversations = InMemoryIncidentConversation(open_ids=["C0INCIDENT"])
        self.audit = InMemoryAuditTrail()

    async def change(
        self, by: str = "U0CMD", *, add: tuple[str, ...] = (), remove: tuple[str, ...] = (), policy: MemberPolicy = POLICY
    ):
        caller = AuditCaller(actor=slack_actor_reference(team_id="T0TEAM", user_id=by), surface=AuditSurface.CHAT)
        request = MemberChangeRequest(conversation=CHANNEL, by=by, add=add, remove=remove, at=AT)
        return await change_members(
            caller,
            request,
            incidents=self.incidents,
            people=self.people,
            store=self.store,
            conversations=self.conversations,
            audit=self.audit,
            policy=policy,
        )

    async def stored(self) -> list[str]:
        return [member.person_id for member in (await self.store.list_for_incident("inc-1")).data or ()]


async def test_the_commander_adds_a_person_who_is_stored_audited_and_invited() -> None:
    """One row naming who added them, one applied incident.member.add, one invite to the private channel."""
    world = World()

    result = await world.change(add=("U0ERIN",))

    assert result.data is not None
    assert result.data.picks == (PickResult("U0ERIN", PickOutcome.ADDED),)
    assert result.data.conversation.outcome is StageOutcome.DONE
    assert (await world.store.get("inc-1", world.erin.id)).data == IncidentMember(
        "inc-1", world.erin.id, MemberSource.ADDED, world.alice.id, AT
    )
    [event] = world.audit.events
    assert (event.action, event.outcome, event.target.kind, event.target.id) == (
        "incident.member.add",
        AuditOutcome.APPLIED,
        "incident_member",
        f"inc-1/{world.erin.id}",
    )
    assert world.conversations.invited_to(CHANNEL) == ("U0ERIN",)


async def test_removing_a_member_deletes_the_row_audits_it_and_removes_them_from_the_channel() -> None:
    world = World()
    await world.change(add=("U0ERIN",))

    result = await world.change(remove=("U0ERIN",))

    assert result.data is not None and result.data.picks == (PickResult("U0ERIN", PickOutcome.REMOVED),)
    assert await world.stored() == []
    assert [event.action for event in world.audit.events] == ["incident.member.add", "incident.member.remove"]
    assert world.conversations.removed_from(CHANNEL) == ("U0ERIN",)


async def test_removing_a_person_removes_every_slack_account_linked_to_them_from_the_channel() -> None:
    """The row is per person, so taking one of their accounts off ends the membership for all of them.

    Erin holds two Slack accounts; a removal picked through one kicks both, so neither keeps access.
    """
    world = World()
    world.erin = world.people.add("erin", "U0ERIN", "U0ERIN2")
    await world.change(add=("U0ERIN",))

    result = await world.change(remove=("U0ERIN",))

    assert result.data is not None and result.data.conversation.outcome is StageOutcome.DONE
    assert await world.stored() == []
    assert world.conversations.removed_from(CHANNEL) == ("U0ERIN", "U0ERIN2")


async def test_when_a_removed_persons_accounts_cannot_be_read_the_picked_one_is_kicked_and_the_channel_reported() -> None:
    """The membership is gone; the picked account still leaves, and the channel step fails so the submitter checks it."""
    world = World()
    await world.change(add=("U0ERIN",))
    world.people.failing_links.add(world.erin.id)

    result = await world.change(remove=("U0ERIN",))

    assert result.data is not None
    assert result.data.picks == (PickResult("U0ERIN", PickOutcome.REMOVED),)
    assert result.data.conversation.outcome is StageOutcome.FAILED
    assert world.conversations.removed_from(CHANNEL) == ("U0ERIN",)


@pytest.mark.parametrize(("side", "action"), [("add", "incident.member.add"), ("remove", "incident.member.remove")])
async def test_a_pick_whose_person_cannot_be_read_fails_with_one_failed_audit_record(side: str, action: str) -> None:
    """A failed person read is a failed pick: audited as failed on the Slack account, nothing written or followed."""
    world = World()
    world.people.failing_accounts.add("U0ERIN")

    result = await (world.change(add=("U0ERIN",)) if side == "add" else world.change(remove=("U0ERIN",)))

    assert result.data is not None and result.data.picks == (PickResult("U0ERIN", PickOutcome.FAILED),)
    [event] = world.audit.events
    assert (event.action, event.outcome, event.target.id, event.error_code) == (
        action,
        AuditOutcome.FAILED,
        "inc-1/slack:U0ERIN",
        ErrorCode.INCIDENT_MEMBER_WRITE_FAILED,
    )
    assert await world.stored() == []
    assert result.data.conversation.outcome is StageOutcome.SKIPPED


async def test_someone_without_a_member_change_role_is_refused_once_and_nothing_changes() -> None:
    """Erin holds no role and the commander's role is held: INCIDENT_ROLE_REQUIRED, one refused record."""
    world = World()

    result = await world.change("U0ERIN", add=("U0CMD",), remove=("U0OTHER",))

    assert result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED
    assert await world.stored() == []
    [event] = world.audit.events
    assert (event.outcome, event.error_code, event.target.kind) == (
        AuditOutcome.REFUSED,
        ErrorCode.INCIDENT_ROLE_REQUIRED,
        "incident",
    )


async def test_the_declarer_may_change_members_when_nobody_holds_a_change_role() -> None:
    world = World(commander=None)
    world.people.add("dana", "U0DECLARER")

    result = await world.change("U0DECLARER", add=("U0ERIN",))

    assert result.data is not None and result.data.picks == (PickResult("U0ERIN", PickOutcome.ADDED),)


async def test_a_changer_who_is_no_person_is_refused() -> None:
    """added_by stores a person id, so the submitter must be one."""
    world = World(commander="U0NOBODY")

    result = await world.change("U0NOBODY", add=("U0ERIN",))

    assert result.error_code == ErrorCode.PERSON_NOT_LINKED
    assert await world.stored() == []
    assert world.audit.events[0].outcome is AuditOutcome.REFUSED


async def test_unlinked_and_inactive_picks_are_refused_and_the_rest_still_applies() -> None:
    """A bot, a guest or a Slack Connect user is never linked; an inactive person is no member."""
    world = World()
    world.people.add("gone", "U0GONE", active=False)

    result = await world.change(add=("U0BOT", "U0GONE", "U0ERIN"))

    assert result.data is not None
    assert result.data.picks == (
        PickResult("U0BOT", PickOutcome.UNLINKED),
        PickResult("U0GONE", PickOutcome.INACTIVE),
        PickResult("U0ERIN", PickOutcome.ADDED),
    )
    assert await world.stored() == [world.erin.id]
    assert [(event.outcome, event.error_code) for event in world.audit.events] == [
        (AuditOutcome.REFUSED, ErrorCode.PERSON_NOT_LINKED),
        (AuditOutcome.REFUSED, ErrorCode.PERSON_INACTIVE),
        (AuditOutcome.APPLIED, None),
    ]


async def test_a_role_holder_needs_no_row_and_one_already_added_is_not_written_again() -> None:
    world = World()
    await world.change(add=("U0ERIN",))

    result = await world.change(add=("U0CMD", "U0ERIN"))

    assert result.data is not None
    assert result.data.picks == (PickResult("U0CMD", PickOutcome.HOLDS_ROLE), PickResult("U0ERIN", PickOutcome.ALREADY))
    assert await world.stored() == [world.erin.id]
    assert len(world.audit.events) == 1


async def test_removing_a_role_holder_keeps_their_membership_through_the_role() -> None:
    """Alice was added by hand and commands: the row goes, she stays a member while she holds the role."""
    world = World()
    await world.store.add(IncidentMember("inc-1", world.alice.id, MemberSource.ADDED, world.alice.id, AT))

    result = await world.change(remove=("U0CMD",))

    assert result.data is not None and result.data.picks == (PickResult("U0CMD", PickOutcome.REMOVED_KEEPS_ROLE),)
    assert await world.stored() == []
    assert world.conversations.removed_from(CHANNEL) == ()


async def test_adds_past_the_limit_are_refused() -> None:
    """max_added counts the rows already stored."""
    world = World()
    for name in ("p1", "p2", "p3"):
        world.people.add(name, f"U0{name.upper()}")
    world.people.add("p4", "U0P4")

    result = await world.change(add=("U0P1", "U0P2", "U0P3", "U0P4"))

    assert result.data is not None
    assert [pick.outcome for pick in result.data.picks] == [PickOutcome.ADDED] * 3 + [PickOutcome.LIMIT]
    assert len(await world.stored()) == 3


async def test_a_public_conversation_is_left_as_it_is() -> None:
    """Anyone can open a public channel, so nobody is invited or removed there."""
    world = World(private=False)

    result = await world.change(add=("U0ERIN",))

    assert result.data is not None and result.data.conversation.outcome is StageOutcome.SKIPPED
    assert world.conversations.invited_to(CHANNEL) == ()


async def test_a_channel_refusal_is_reported_and_never_undoes_the_membership() -> None:
    """Slack refuses the invite after the row is written: the row stays and the follower is FAILED."""
    world = World(archived=True)

    result = await world.change(add=("U0ERIN",))

    assert result.data is not None and result.data.conversation.outcome is StageOutcome.FAILED
    assert await world.stored() == [world.erin.id]


async def test_switched_off_nothing_is_changed() -> None:
    world = World()

    result = await world.change(add=("U0ERIN",), policy=replace(POLICY, enabled=False))

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.FEATURE_DISABLED
    assert await world.stored() == [] and world.audit.events == []


async def test_a_conversation_that_is_no_incident_is_refused() -> None:
    world = World()

    result = await change_members(
        AuditCaller(actor=slack_actor_reference(team_id="T0TEAM", user_id="U0CMD"), surface=AuditSurface.CHAT),
        MemberChangeRequest(conversation=slack_conversation("C0OTHER"), by="U0CMD", add=("U0ERIN",), remove=(), at=AT),
        incidents=world.incidents,
        people=world.people,
        store=world.store,
        conversations=world.conversations,
        audit=world.audit,
        policy=POLICY,
    )

    assert result.error_code == ErrorCode.NOT_AN_INCIDENT
    assert person_id("erin") not in await world.stored()
