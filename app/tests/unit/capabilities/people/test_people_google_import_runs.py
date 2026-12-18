"""Behaviour tests for the IdP identity import, run over the in-memory directory and people stores.

The directory is the capability's in-memory fake seeded with Directory users, the people store
runs on the in-memory records store and the audit trail is the in-memory trail, so each test
observes what an import run writes: people and their identities, profile refreshes, status changes
and audit events, and the counts its report returns. Two runs over the same listing prove the import
is idempotent; a dry run proves nothing is written while the same counts are reported.
"""

from typing import Any

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditSurface
from capabilities.directory.adapters.in_memory import InMemoryDirectoryProvider
from capabilities.directory.api import DirectoryGroup, DirectoryMember, DirectoryUser
from capabilities.people.api import Identity, IdentityProvider, Person, PersonStatus, Provenance
from capabilities.people.domain import EmailKeyer
from capabilities.people.service import GOOGLE_IMPORT_JOB, IdentityImport, ImportPolicy, ImportReport
from capabilities.people.store.items import people_table
from capabilities.people.store.keys import claim_key
from capabilities.people.store.people import RecordPeople
from contracts.operations import OperationResult, OperationStatus
from contracts.operations.codes import ErrorCode
from contracts.records import RemoveAttribute
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

KEYER = EmailKeyer.from_secret("a-test-email-key-secret-of-32-chars!")

TENANT = "C0123abc"
TABLE = people_table("sre_bot_people")
NON_HUMAN = "03nonhuman"
NON_HUMAN_GROUP = DirectoryGroup(group_email="non-human@example.test", group_slug="non-human", provider_group_id=NON_HUMAN)


def _user(n: int, **fields: Any) -> DirectoryUser:
    values: dict[str, Any] = {
        "email": f"user{n}@example.test",
        "provider_user_id": f"10000{n}",
        "display_name": f"User {n}",
        "is_active": True,
        "provider": "google",
        "tenant_id": TENANT,
        "org_unit_path": "/Staff",
    }
    return DirectoryUser(**(values | fields))


def _directory(users: list[DirectoryUser], non_human: tuple[int, ...] = (), **kwargs: Any) -> InMemoryDirectoryProvider:
    """The directory listing ``users``, with the non-human group holding users ``non_human`` and a group member."""
    members = [
        DirectoryMember(email=f"user{n}@example.test", provider_user_id=f"10000{n}", member_type="USER") for n in non_human
    ]
    members.append(DirectoryMember(email="nested@example.test", membership_id="g9", member_type="GROUP"))
    return InMemoryDirectoryProvider(
        users=users, groups=[NON_HUMAN_GROUP], members={NON_HUMAN_GROUP.group_email: members}, **kwargs
    )


def _identity(n: int) -> Identity:
    return Identity(IdentityProvider.GOOGLE, TENANT, f"10000{n}")


class World:
    """The stores one test's import runs share, and a way to run it over a listing."""

    def __init__(self, **policy: Any) -> None:
        self.records = InMemoryRecordStore()
        self.audit = InMemoryAuditTrail()
        self.people = RecordPeople(self.records, TABLE, self.audit, max_merge_hops=5, keyer=KEYER)
        self.policy = ImportPolicy(
            idp=IdentityProvider.GOOGLE,
            tenant=TENANT,
            non_human_groups=policy.pop("non_human_groups", ()),
            max_deactivations=policy.pop("max_deactivations", 25),
            max_identities=policy.pop("max_identities", 100),
        )
        assert not policy

    async def run(
        self,
        users: list[DirectoryUser],
        *,
        apply: bool = True,
        people: RecordPeople | None = None,
        non_human: tuple[int, ...] = (),
    ) -> ImportReport:
        result = await self.run_result(_directory(users, non_human), apply=apply, people=people)
        assert result.is_success and result.data is not None, result
        return result.data

    async def run_result(
        self, directory: InMemoryDirectoryProvider, *, apply: bool = True, people: RecordPeople | None = None
    ) -> OperationResult[ImportReport]:
        return await IdentityImport(people or self.people, directory, self.policy).run(apply=apply)

    async def person(self, n: int) -> Person | None:
        return (await self.people.person_for(_identity(n))).data

    def items(self) -> list[dict[str, object]]:
        return list(self.records.read_all(TABLE, max_items=1000).data or [])


async def test_each_active_member_becomes_one_person_with_a_google_identity() -> None:
    world = World()

    report = await world.run([_user(1), _user(2)])

    assert (report.listed, report.created) == (2, 2)
    alice = await world.person(1)
    assert alice is not None and alice.primary_identity == _identity(1) and alice.status is PersonStatus.ACTIVE
    assert (alice.profile.display_name, alice.profile.email) == ("User 1", "user1@example.test")
    (link,) = (await world.people.links(alice.id)).data or ()
    assert link.provenance is Provenance.IDP
    actors = {(event.actor.issuer, event.actor.subject, event.surface) for event in world.audit.events}
    assert actors == {("sre-bot", f"job:{GOOGLE_IMPORT_JOB}", AuditSurface.JOB)}


async def test_a_second_run_over_the_same_listing_writes_nothing() -> None:
    world = World()
    users = [_user(1), _user(2, manager_email="user1@example.test")]
    await world.run(users)
    items, events = world.items(), len(world.audit.events)

    report = await world.run(users)

    assert (report.created, report.refreshed, report.unchanged) == (0, 0, 2)
    assert world.items() == items
    assert len(world.audit.events) == events


async def test_a_renamed_user_keeps_the_person_and_identity_with_the_new_email() -> None:
    world = World()
    await world.run([_user(1)])
    before = await world.person(1)

    report = await world.run([_user(1, email="renamed@example.test")])

    after = await world.person(1)
    assert before is not None and after is not None and after.id == before.id
    assert after.profile.email == "renamed@example.test"
    assert report.refreshed == 1


@pytest.mark.parametrize(
    ("later", "reason"),
    [
        ({"is_active": False}, "suspended"),
        ({"archived": True}, "archived"),
        ({"is_guest": True}, "out_of_scope"),
        (None, "absent"),
    ],
)
async def test_a_user_who_leaves_turns_inactive_and_is_kept(later: dict[str, Any] | None, reason: str) -> None:
    world = World(non_human_groups=(NON_HUMAN,))
    await world.run([_user(1), _user(2)])
    person = await world.person(1)

    report = await world.run([_user(1, **later), _user(2)] if later is not None else [_user(2)])

    after = await world.person(1)
    assert person is not None and after is not None and after.id == person.id
    assert after.status is PersonStatus.INACTIVE and after.inactive_since is not None
    assert report.deactivated == 1
    event = world.audit.events[-1]
    assert (event.action, event.reason) == ("people.person.deactivate", reason)


async def test_a_returning_user_reactivates_the_same_person() -> None:
    world = World()
    await world.run([_user(1), _user(2)])
    await world.run([_user(1, is_active=False), _user(2)])

    report = await world.run([_user(1), _user(2)])

    person = await world.person(1)
    assert person is not None and person.status is PersonStatus.ACTIVE and person.inactive_since is None
    assert report.reactivated == 1


async def test_an_email_given_to_a_new_user_makes_a_new_person() -> None:
    world = World()
    await world.run([_user(1), _user(2)])
    old = await world.person(1)

    await world.run([_user(9, email="user1@example.test"), _user(2)])

    new = await world.person(9)
    assert old is not None and new is not None and new.id != old.id
    assert new.profile.email == "user1@example.test"
    stale = await world.person(1)
    assert stale is not None and stale.status is PersonStatus.INACTIVE


async def test_guests_non_human_group_members_other_tenants_and_inactive_newcomers_never_become_people() -> None:
    world = World(non_human_groups=(NON_HUMAN,))
    users = [
        _user(1, is_guest=True),
        _user(2),
        _user(3),
        _user(4, tenant_id="C0999zzz"),
        _user(5, is_active=False),
        _user(6, archived=True),
        _user(7),
    ]

    report = await world.run(users, non_human=(2, 3))

    assert [n for n in range(1, 8) if await world.person(n) is not None] == [7]
    assert (report.skipped_guest, report.skipped_non_human, report.skipped_other_tenant, report.skipped_inactive) == (
        1,
        2,
        1,
        2,
    )


async def test_a_manager_is_held_as_a_person_id_even_when_both_arrive_in_one_run() -> None:
    world = World()

    report = await world.run([_user(2, manager_email="user1@example.test"), _user(1)])

    manager, report_to = await world.person(1), await world.person(2)
    assert manager is not None and report_to is not None
    assert report_to.profile.manager_id == manager.id
    assert report.manager_unresolved == 0


async def test_a_manager_outside_the_kept_listing_is_unresolved_and_cleared_when_they_leave() -> None:
    world = World()
    await world.run([_user(1), _user(2, manager_email="user1@example.test"), _user(3, manager_email="nobody@example.test")])

    report = await world.run(
        [_user(1, is_active=False), _user(2, manager_email="user1@example.test"), _user(3, manager_email="nobody@example.test")]
    )

    report_to = await world.person(2)
    assert report_to is not None and report_to.profile.manager_id is None
    assert report.manager_unresolved == 2


async def test_more_deactivations_than_the_guard_allows_deactivate_nobody_but_still_create() -> None:
    world = World(max_deactivations=2)
    await world.run([_user(1), _user(2), _user(3), _user(4)])

    report = await world.run([_user(4), _user(5)])

    assert report.guard_tripped and report.deactivated == 0 and report.would_deactivate == 3
    statuses = [person.status if (person := await world.person(n)) else None for n in (1, 2, 3)]
    assert statuses == [PersonStatus.ACTIVE] * 3
    assert report.created == 1


async def test_an_empty_listing_deactivates_nobody() -> None:
    world = World()
    await world.run([_user(1)])

    report = await world.run([])

    assert report.guard_tripped and report.deactivated == 0
    person = await world.person(1)
    assert person is not None and person.status is PersonStatus.ACTIVE


async def test_a_dry_run_writes_nothing_and_reports_what_it_would_write() -> None:
    """The dry run counts the creates and the manager refresh that applying the same listing performs."""
    world = World()
    users = [_user(1), _user(2, manager_email="user1@example.test")]

    dry = await world.run(users, apply=False)

    assert world.items() == [] and world.audit.events == []
    applied = await World().run(users)
    assert (dry.applied, applied.applied) == (False, True)
    assert (dry.created, dry.refreshed, dry.unchanged) == (applied.created, applied.refreshed, applied.unchanged) == (2, 1, 0)


async def test_a_listing_whose_kept_users_are_all_inactive_deactivates_nobody_absent() -> None:
    """Suspended or archived users alone are no evidence the listing is whole: the guard holds."""
    world = World()
    await world.run([_user(1), _user(2), _user(3)])

    report = await world.run([_user(1, is_active=False), _user(2, archived=True)])

    assert report.guard_tripped and report.deactivated == 0
    person = await world.person(3)
    assert person is not None and person.status is PersonStatus.ACTIVE


async def test_a_failed_listing_writes_nothing() -> None:
    world = World()
    failing = InMemoryDirectoryProvider(
        results={"list_users": OperationResult.error(OperationStatus.TRANSIENT_ERROR, "directory down")}
    )

    result = await world.run_result(failing)

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert world.items() == []


async def test_more_stored_identities_than_expected_fails_the_run() -> None:
    world = World(max_identities=1)
    world_big = World()
    world_big.records, world_big.people = world.records, world.people
    await world_big.run([_user(1), _user(2)])

    result = await world.run_result(InMemoryDirectoryProvider(users=[_user(1), _user(2)]))

    assert result.error_code == ErrorCode.PEOPLE_IDENTITIES_LIMIT_EXCEEDED


async def test_a_listing_that_would_hold_more_identities_than_expected_fails_before_any_write() -> None:
    world = World(max_identities=1)

    result = await world.run_result(InMemoryDirectoryProvider(users=[_user(1), _user(2)]))

    assert result.error_code == ErrorCode.PEOPLE_IDENTITIES_LIMIT_EXCEEDED
    assert world.items() == []


class _RefusingPeople(RecordPeople):
    """The store, refusing to create the person of one identity with the given result."""

    def __init__(self, world: World, subject: str, refusal: OperationResult[Person]) -> None:
        super().__init__(world.records, TABLE, world.audit, max_merge_hops=5, keyer=KEYER)
        self._subject, self._refusal = subject, refusal

    async def create_person(self, caller, identity, profile, *, fingerprint=None):  # type: ignore[no-untyped-def,override]
        if identity.subject == self._subject:
            return self._refusal
        return await super().create_person(caller, identity, profile, fingerprint=fingerprint)


async def test_a_permanent_refusal_for_one_user_is_counted_and_the_run_goes_on() -> None:
    world = World()
    refusing = _RefusingPeople(world, "100001", OperationResult.permanent_error("claimed", error_code=ErrorCode.ALREADY_CLAIMED))

    report = await world.run([_user(1), _user(2)], people=refusing)

    assert (report.failed, report.created, report.stopped) == (1, 1, False)


async def test_a_transient_store_error_stops_the_run() -> None:
    world = World()
    refusing = _RefusingPeople(world, "100001", OperationResult.transient_error("throttled"))

    report = await world.run([_user(1), _user(2)], people=refusing)

    assert report.stopped and report.failed == 1
    assert report.created == 0


async def test_each_identity_claim_carries_the_key_of_its_email() -> None:
    world = World()

    await world.run([_user(1)])

    (state,) = (await world.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert state.email_key == KEYER.of("user1@example.test").value  # type: ignore[union-attr]


async def test_a_run_without_an_email_key_secret_fails_before_listing() -> None:
    """Identities written without their key could never be matched, so the run writes nothing and names the secret."""
    world = World()
    unkeyed = RecordPeople(world.records, TABLE, world.audit, max_merge_hops=5, keyer=None)

    result = await world.run_result(_directory([_user(1)]), people=unkeyed)

    assert result.error_code == ErrorCode.PEOPLE_EMAIL_KEY_UNCONFIGURED
    assert await world.person(1) is None


async def test_a_claim_without_an_email_key_gets_one_once_without_an_audit_event() -> None:
    world = World()
    await world.run([_user(1)])
    world.records.update(TABLE, claim_key(_identity(1)), [RemoveAttribute("email_key")])
    events = len(world.audit.events)

    backfill = await world.run([_user(1)])
    again = await world.run([_user(1)])

    assert (backfill.email_keyed, backfill.refreshed, again.email_keyed) == (1, 0, 0)
    assert len(world.audit.events) == events
    (state,) = (await world.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert state.email_key is not None


async def test_a_changed_email_moves_the_key_with_the_profile() -> None:
    world = World()
    await world.run([_user(1)])

    report = await world.run([_user(1, email="renamed@example.test")])

    assert report.refreshed == 1
    (state,) = (await world.people.identities_in(IdentityProvider.GOOGLE, TENANT, max_items=10)).data or ()
    assert state.email_key == KEYER.of("renamed@example.test").value  # type: ignore[union-attr]


async def test_a_dry_run_counts_the_claims_it_would_key() -> None:
    world = World()
    await world.run([_user(1)])
    world.records.update(TABLE, claim_key(_identity(1)), [RemoveAttribute("email_key")])

    report = await world.run([_user(1)], apply=False)

    assert report.email_keyed == 1


async def test_a_person_whose_user_joins_a_non_human_group_turns_inactive() -> None:
    world = World(non_human_groups=(NON_HUMAN,))
    await world.run([_user(1), _user(2)])

    report = await world.run([_user(1), _user(2)], non_human=(1,))

    after = await world.person(1)
    assert after is not None and after.status is PersonStatus.INACTIVE
    assert (report.skipped_non_human, report.deactivated) == (1, 1)
    assert world.audit.events[-1].reason == "out_of_scope"


async def test_a_group_member_of_another_type_or_with_another_id_is_not_skipped() -> None:
    world = World(non_human_groups=(NON_HUMAN,))
    other = DirectoryMember(email="user1@example.test", provider_user_id="999", member_type="USER")
    directory = InMemoryDirectoryProvider(
        users=[_user(1)], groups=[NON_HUMAN_GROUP], members={NON_HUMAN_GROUP.group_email: [other]}
    )

    result = await world.run_result(directory)

    assert result.data is not None and (result.data.created, result.data.skipped_non_human) == (1, 0)


@pytest.mark.parametrize(
    "failure",
    [
        OperationResult.transient_error("directory unavailable", error_code=ErrorCode.CONNECTION_ERROR),
        OperationResult.error(OperationStatus.NOT_FOUND, "no such group", "NOT_FOUND"),
    ],
    ids=["unreadable", "unknown"],
)
async def test_a_non_human_group_the_run_cannot_read_fails_it_before_any_write(failure: OperationResult[Any]) -> None:
    world = World(non_human_groups=(NON_HUMAN,))
    directory = _directory([_user(1)], results={"get_group_members": failure})

    result = await world.run_result(directory)

    assert result.status is failure.status
    assert world.items() == []


async def test_without_non_human_groups_no_group_is_read() -> None:
    world = World()
    directory = _directory([_user(1)])

    await world.run_result(directory)

    assert [name for name, _ in directory.calls if name == "get_group_members"] == []
