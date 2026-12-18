"""Who is a member of an incident, read fresh on every check (decisions/incident-coordination.md, Members).

A member is a person: one of their linked Slack accounts holds a role or declared the incident
(computed from the incident in hand, never stored), or they were added by hand (the member store).
An inactive person, a caller who is no person and a read that fails grant nothing. People is the
in-memory StubPeople; the member store runs over InMemoryRecordStore; the incident comes from the
incident factory with its role fields set per case.
"""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from contracts.security import ActorKind, ActorReference, slack_actor_reference
from features.incident.core.api import IncidentMember, MemberSource
from features.incident.core.store import RecordMemberStore, members_table
from features.incident.response.service.members import (
    DECLARER,
    HolderStatus,
    IncidentMembers,
    Membership,
    RoleHolder,
    caller_person,
)
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import declared_incident
from tests.factories.people import SLACK_TENANT, StubPeople, person_id

pytestmark = pytest.mark.unit

AT = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)
INCIDENT = replace(declared_incident("inc-1", security_incident=True), declared_by="U0DECLARER", incident_commander="U0CMD")


def _members(people: StubPeople, *, enabled: bool = True) -> tuple[IncidentMembers, RecordMemberStore]:
    store = RecordMemberStore(InMemoryRecordStore(), members_table("members"))
    return IncidentMembers(people, store, slack_tenant=SLACK_TENANT, enabled=enabled), store


async def _add(store: RecordMemberStore, name: str, incident_id: str = "inc-1") -> None:
    await store.add(IncidentMember(incident_id, person_id(name), MemberSource.ADDED, person_id("adder"), AT))


async def test_a_person_whose_slack_account_holds_a_role_is_a_member() -> None:
    """The commander's account is linked to alice, so alice is a member; bob holds nothing and is not."""
    people = StubPeople()
    alice = people.add("alice", "U0CMD")
    bob = people.add("bob", "U0BOB")
    members, _ = _members(people)

    assert await members.is_member(INCIDENT, alice) is True
    assert await members.is_member(INCIDENT, bob) is False


async def test_the_declarer_is_a_member() -> None:
    """declared_by counts like a role."""
    people = StubPeople()
    dana = people.add("dana", "U0DECLARER")
    members, _ = _members(people)

    assert await members.is_member(INCIDENT, dana) is True


async def test_a_person_added_by_hand_is_a_member_of_that_incident_only() -> None:
    """The stored member is one of inc-1, not of inc-2."""
    people = StubPeople()
    erin = people.add("erin", "U0ERIN")
    members, store = _members(people)
    await _add(store, "erin")

    assert await members.is_member(INCIDENT, erin) is True
    assert await members.is_member(replace(INCIDENT, id="inc-2"), erin) is False


async def test_losing_the_role_ends_membership_on_the_next_read() -> None:
    """Nothing is copied: once the commander changes, the former holder is no member."""
    people = StubPeople()
    alice = people.add("alice", "U0CMD")
    members, _ = _members(people)

    assert await members.is_member(replace(INCIDENT, incident_commander="U0OTHER"), alice) is False


async def test_an_inactive_person_is_no_member_whatever_they_hold() -> None:
    """Holding a role or a stored membership grants nothing once the person is inactive."""
    people = StubPeople()
    gone = people.add("gone", "U0CMD", active=False)
    members, store = _members(people)
    await _add(store, "gone")

    assert await members.is_member(INCIDENT, gone) is False


async def test_no_person_is_no_member_and_reads_nothing() -> None:
    """An unlinked caller resolves to None: no member, and no people read is made for it."""
    people = StubPeople()
    members, _ = _members(people)

    assert await members.is_member(INCIDENT, None) is False
    assert people.reads == 0


async def test_a_failed_people_read_proves_nothing_but_a_stored_membership_still_counts() -> None:
    """Links unreadable: the role match cannot be made, so it is no; an added member is read from the store."""
    people = StubPeople()
    alice = people.add("alice", "U0CMD")
    erin = people.add("erin", "U0ERIN")
    members, store = _members(people)
    await _add(store, "erin")
    people.fail_reads = True

    assert await members.is_member(INCIDENT, alice) is False
    assert await members.is_member(INCIDENT, erin) is True


async def test_switched_off_no_one_is_a_member() -> None:
    """members_enabled false: neither a role nor a stored membership grants anything."""
    people = StubPeople()
    alice = people.add("alice", "U0CMD")
    members, store = _members(people, enabled=False)
    await _add(store, "alice")

    assert await members.is_member(INCIDENT, alice) is False


async def test_the_roster_names_role_holders_and_members_as_person_ids() -> None:
    """Roles map to linked, unlinked or unheld; members merge role holders and hand additions, inactive left out."""
    people = StubPeople()
    alice = people.add("alice", "U0CMD")
    erin = people.add("erin", "U0ERIN")
    people.add("gone", "U0GONE", active=False)
    members, store = _members(people)
    await _add(store, "erin")
    await _add(store, "gone")
    incident = replace(INCIDENT, operations_lead="U0CMD")

    roster = (await members.roster(incident)).data

    assert roster is not None
    assert roster.roles["incident_commander"] == RoleHolder(HolderStatus.LINKED, alice.id)
    assert roster.roles[DECLARER] == RoleHolder(HolderStatus.UNLINKED, None)
    assert roster.roles["policy_lead"] is None
    assert roster.members == tuple(
        sorted(
            (
                Membership(alice.id, roles=("incident_commander", "operations_lead"), added=False),
                Membership(erin.id, roles=(), added=True),
            ),
            key=lambda member: member.person_id,
        )
    )


async def test_a_role_holder_who_cannot_be_read_is_unavailable_in_the_roster() -> None:
    """A people read that fails marks the role unavailable instead of failing the roster."""
    people = StubPeople()
    members, _ = _members(people)
    people.fail_reads = True

    roster = (await members.roster(INCIDENT)).data

    assert roster is not None
    assert roster.roles["incident_commander"] == RoleHolder(HolderStatus.UNAVAILABLE, None)


async def test_a_slack_caller_resolves_to_the_person_holding_their_account() -> None:
    """The Slack actor's user id under the configured tenant; an unlinked account is None."""
    people = StubPeople()
    alice = people.add("alice", "U0CMD")

    found = await caller_person(people, SLACK_TENANT, slack_actor_reference(team_id="T0TEAM", user_id="U0CMD"))
    unlinked = await caller_person(people, SLACK_TENANT, slack_actor_reference(team_id="T0TEAM", user_id="U0NOBODY"))

    assert found.data == alice
    assert unlinked.is_success and unlinked.data is None


async def test_a_caller_outside_slack_is_no_person_until_the_entry_point_resolves_them() -> None:
    """An HTTP caller's issuer is not Slack: None, without a people read."""
    people = StubPeople()
    actor = ActorReference(ActorKind.USER, "https://backstage.example", "user:default/alice", "alice@example.ca")

    result = await caller_person(people, SLACK_TENANT, actor)

    assert result.is_success and result.data is None
    assert people.reads == 0
