"""Behaviour tests for the Slack account import, run over a fake member listing and the in-memory people store.

People come from the real Google identity import over the directory capability's in-memory fake, so
identity claims carry the email keys the Slack import matches. The Slack listing is a fake of the
``SlackMembers`` port, the people store runs on the in-memory records store and the audit trail is
the in-memory trail, so each test observes the accounts, links, flags and audit events a run writes
and the counts it reports. A second run over the same listing proves the import idempotent; a dry
run proves nothing is written while the same counts are reported.
"""

from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.directory.adapters.in_memory import InMemoryDirectoryProvider
from capabilities.directory.api import DirectoryUser
from capabilities.people.api import Account, IdentityProvider, Platform, Provenance
from capabilities.people.domain import (
    AccountState,
    EmailKeyer,
    FlagReason,
    NoticeBy,
    SlackMember,
    SlackMembership,
    SsoEmailSource,
)
from capabilities.people.service import (
    SLACK_IMPORT_JOB,
    IdentityImport,
    ImportPolicy,
    SlackAccountImport,
    SlackImportPolicy,
    SlackImportReport,
)
from capabilities.people.store.items import people_table
from capabilities.people.store.people import RecordPeople
from contracts.operations import OperationResult, OperationStatus
from contracts.operations.codes import ErrorCode
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

KEYER = EmailKeyer.from_secret("a-test-email-key-secret-of-32-chars!")

GOOGLE = "C0123abc"
TEAM = "T0001"
TODAY = date(2026, 12, 17)
TABLE = people_table("sre_bot_people")
SOURCE = SsoEmailSource(
    platform=Platform.SLACK,
    tenant=TEAM,
    idp=IdentityProvider.GOOGLE,
    idp_tenant=GOOGLE,
    allowed_domains=frozenset({"example.test"}),
    confirmed_on=date(2026, 12, 1),
)


def _user(n: int) -> DirectoryUser:
    return DirectoryUser(
        email=f"user{n}@example.test",
        provider_user_id=f"10000{n}",
        display_name=f"User {n}",
        is_active=True,
        provider="google",
        tenant_id=GOOGLE,
        org_unit_path="/Staff",
    )


def _member(n: int, **fields: Any) -> SlackMember:
    values: dict[str, Any] = {
        "user_id": f"U{n:04d}",
        "team_id": TEAM,
        "display_name": f"User {n}",
        "email": f"user{n}@example.test",
    }
    return SlackMember(**(values | fields))


class FakeMembers:
    """The Slack listing port: a fixed list of members, or a fixed failure."""

    def __init__(self, members: list[SlackMember] | None = None, *, failure: OperationResult[Any] | None = None) -> None:
        self.members = members or []
        self.failure = failure

    async def list_members(self) -> OperationResult[list[SlackMember]]:
        if self.failure is not None:
            return OperationResult.error(self.failure.status, self.failure.message or "failed", self.failure.error_code)
        return OperationResult.success(data=list(self.members))


class World:
    """The stores one test's imports share."""

    def __init__(self, *, source: SsoEmailSource | None = SOURCE, **policy: Any) -> None:
        self.records = InMemoryRecordStore()
        self.audit = InMemoryAuditTrail()
        self.people = RecordPeople(self.records, TABLE, self.audit, max_merge_hops=5, keyer=KEYER)
        self.policy = SlackImportPolicy(
            tenant=TEAM,
            team_id=TEAM,
            enterprise_id=policy.pop("enterprise_id", None),
            source=source,
            max_deactivations=policy.pop("max_deactivations", 25),
            max_accounts=policy.pop("max_accounts", 100),
            max_identities=100,
            reconfirm_days=365,
            notice=policy.pop("notice", False),
        )
        assert not policy

    async def seed(self, *numbers: int) -> None:
        directory = InMemoryDirectoryProvider(users=[_user(n) for n in numbers])
        policy = ImportPolicy(idp=IdentityProvider.GOOGLE, tenant=GOOGLE, max_identities=100)
        result = await IdentityImport(self.people, directory, policy).run(apply=True)
        assert result.is_success, result

    async def run(
        self, members: list[SlackMember], *, apply: bool = True, source: SsoEmailSource | None = SOURCE
    ) -> SlackImportReport:
        result = await self.run_result(FakeMembers(members), apply=apply, source=source)
        assert result.is_success and result.data is not None, result
        return result.data

    async def run_result(
        self, members: FakeMembers, *, apply: bool = True, source: SsoEmailSource | None = SOURCE
    ) -> OperationResult[SlackImportReport]:
        policy = replace(self.policy, source=source)
        return await SlackAccountImport(self.people, members, policy, today=lambda: TODAY).run(apply=apply)

    async def accounts(self) -> dict[str, AccountState]:
        read = await self.people.accounts_in(Platform.SLACK, TEAM, max_items=100)
        assert read.is_success, read
        return {state.account.account_id: state for state in read.data or ()}

    async def holder(self, n: int) -> str | None:
        person = (await self.people.person_for(Account.slack(TEAM, f"U{n:04d}"))).data
        return person.id if person else None

    async def google_holder(self, n: int) -> str | None:
        from capabilities.people.api import Identity  # noqa: PLC0415 - local to the one helper that needs it

        person = (await self.people.person_for(Identity(IdentityProvider.GOOGLE, GOOGLE, f"10000{n}"))).data
        return person.id if person else None

    def actions(self) -> list[str]:
        return [event.action for event in self.audit.events]

    def items(self) -> list[dict[str, object]]:
        return list(self.records.read_all(TABLE, max_items=1000).data or [])


async def test_each_member_becomes_one_unlinked_account_with_its_attributes_when_no_source_is_configured() -> None:
    world = World(source=None)

    report = await world.run([_member(1), _member(2, guest=True)], source=None)

    accounts = await world.accounts()
    assert (report.listed, report.created, report.linked, report.link_no_source) == (2, 2, 0, 1)
    assert accounts["U0001"].person_id is None
    assert (accounts["U0001"].display_name, accounts["U0001"].email) == ("User 1", "user1@example.test")
    assert accounts["U0001"].membership is SlackMembership.MEMBER and accounts["U0001"].active
    assert accounts["U0002"].membership is SlackMembership.GUEST
    assert not world.actions()


async def test_bots_slack_connect_users_other_teams_and_unknown_deleted_users_are_never_stored() -> None:
    world = World()

    report = await world.run(
        [
            _member(1, bot=True),
            _member(2, stranger=True),
            _member(3, team_id="T9999"),
            _member(4, deleted=True),
            _member(5),
        ]
    )

    assert (report.skipped_bot, report.skipped_other_tenant, report.skipped_deleted, report.created) == (1, 2, 1, 1)
    assert set(await world.accounts()) == {"U0005"}


async def test_a_full_member_matching_one_active_identity_links_by_sso_email_with_an_audit_event() -> None:
    world = World()
    await world.seed(1, 2)

    report = await world.run([_member(1, email="USER1@example.test"), _member(2, guest=True), _member(3)])

    assert (report.created, report.linked, report.link_ineligible, report.link_no_match) == (3, 1, 1, 1)
    assert await world.holder(1) == await world.google_holder(1)
    assert await world.holder(2) is None and await world.holder(3) is None
    person = await world.google_holder(1)
    assert person is not None
    links = (await world.people.links(person)).data or ()
    assert {link.provenance for link in links} == {Provenance.IDP, Provenance.SSO_EMAIL}
    assert world.actions().count("people.link.create") == 3  # two idp links from the seed, one sso_email link
    assert report.email_not_lowercase == 1


async def test_invited_members_unconfirmed_emails_and_other_domains_stay_unlinked() -> None:
    world = World()
    await world.seed(1, 2)

    report = await world.run([_member(1, invited=True), _member(2, email_confirmed=False)])

    assert (report.linked, report.link_ineligible) == (0, 2)
    accounts = await world.accounts()
    assert accounts["U0001"].membership is SlackMembership.INVITED


async def test_a_rerun_over_the_same_listing_writes_nothing() -> None:
    world = World()
    await world.seed(1)
    members = [_member(1), _member(2, guest=True)]
    await world.run(members)
    before = world.items()
    events = len(world.actions())

    report = await world.run(members)

    assert (report.created, report.refreshed, report.linked, report.unchanged) == (0, 0, 0, 2)
    assert world.items() == before and len(world.actions()) == events


async def test_a_changed_display_name_or_membership_refreshes_the_account() -> None:
    world = World(source=None)
    await world.run([_member(1)], source=None)

    report = await world.run([_member(1, display_name="Ada", guest=True)], source=None)

    assert report.refreshed == 1
    account = (await world.accounts())["U0001"]
    assert (account.display_name, account.membership) == ("Ada", SlackMembership.GUEST)


async def test_a_diverged_email_flags_the_link_once_never_moves_it_and_clears_when_it_agrees_again() -> None:
    world = World()
    await world.seed(1, 2)
    await world.run([_member(1)])
    person = await world.holder(1)

    flagged = await world.run([_member(1, email="user2@example.test")])
    still = await world.run([_member(1, email="user2@example.test")])
    cleared = await world.run([_member(1)])

    assert (flagged.flagged_new, still.flagged_new, still.flagged_open, cleared.unflagged) == (1, 0, 1, 1)
    assert await world.holder(1) == person
    assert world.actions().count("people.link.flag") == 1
    assert world.actions().count("people.link.unflag") == 1
    assert (await world.accounts())["U0001"].flag_reason is None


async def test_a_flagged_link_carries_its_reason_on_the_account_and_the_link() -> None:
    world = World()
    await world.seed(1)
    await world.run([_member(1)])

    await world.run([_member(1, guest=True)])

    account = (await world.accounts())["U0001"]
    assert account.flag_reason is FlagReason.INELIGIBLE
    person = await world.holder(1)
    assert person is not None
    (sso,) = [link for link in (await world.people.links(person)).data or () if link.provenance is Provenance.SSO_EMAIL]
    assert sso.flag_reason is FlagReason.INELIGIBLE
    assert any(item.get("pk") == "flag#link" for item in world.items())


async def test_removing_the_source_flags_its_links_and_a_lapsed_confirmation_only_stops_new_ones() -> None:
    world = World()
    await world.seed(1, 2)
    await world.run([_member(1)])

    lapsed = await world.run([_member(1), _member(2)], source=replace(SOURCE, confirmed_on=date(2025, 1, 1)))
    removed = await world.run([_member(1), _member(2)], source=None)

    assert (lapsed.linked, lapsed.link_unconfirmed_source, lapsed.flagged_new) == (0, 1, 0)
    assert removed.flagged_new == 1
    assert (await world.accounts())["U0001"].flag_reason is FlagReason.SOURCE_REMOVED


async def test_a_deleted_member_turns_its_account_inactive_keeps_the_link_and_returns_active() -> None:
    world = World()
    await world.seed(1)
    await world.run([_member(1), _member(2)])
    person = await world.holder(1)

    gone = await world.run([_member(1, deleted=True), _member(2)])
    assert gone.deactivated == 1 and not (await world.accounts())["U0001"].active
    assert await world.holder(1) == person

    back = await world.run([_member(1), _member(2)])
    assert back.reactivated == 1 and (await world.accounts())["U0001"].active


async def test_an_account_absent_from_the_listing_turns_inactive() -> None:
    world = World(source=None)
    await world.run([_member(1), _member(2)], source=None)

    report = await world.run([_member(2)], source=None)

    assert report.deactivated == 1 and not (await world.accounts())["U0001"].active


async def test_more_deactivations_than_the_limit_or_no_member_left_deactivate_nobody() -> None:
    world = World(source=None, max_deactivations=1)
    await world.run([_member(1), _member(2), _member(3)], source=None)

    over = await world.run([_member(3)], source=None)
    empty = await world.run([], source=None)

    assert (over.would_deactivate, over.deactivated, over.guard_tripped) == (2, 0, True)
    assert (empty.deactivated, empty.guard_tripped) == (0, True)
    assert all(state.active for state in (await world.accounts()).values())


async def test_a_dry_run_reports_the_same_counts_and_writes_nothing() -> None:
    world = World()
    await world.seed(1)
    before = world.items()
    events = len(world.actions())

    dry = await world.run([_member(1), _member(2)], apply=False)

    assert (dry.applied, dry.created, dry.linked) == (False, 2, 1)
    assert world.items() == before and len(world.actions()) == events


async def test_a_failed_listing_writes_nothing_and_returns_its_error() -> None:
    world = World()
    failure: OperationResult[list[SlackMember]] = OperationResult.transient_error(
        "rate limited", error_code=ErrorCode.RATE_LIMITED
    )

    result = await world.run_result(FakeMembers(failure=failure))

    assert result.status is OperationStatus.TRANSIENT_ERROR and not world.items()


async def test_a_run_without_an_email_key_secret_fails_before_listing() -> None:
    """No account could be matched, so the run writes nothing and names the missing secret."""
    world = World()
    unkeyed = RecordPeople(world.records, TABLE, world.audit, max_merge_hops=5, keyer=None)

    result = await SlackAccountImport(unkeyed, FakeMembers([_member(1)]), world.policy).run(apply=True)

    assert result.error_code == ErrorCode.PEOPLE_EMAIL_KEY_UNCONFIGURED and not world.items()


async def test_members_carrying_enterprise_ids_without_a_configured_enterprise_stop_the_run_unwritten() -> None:
    world = World()

    report = await world.run([_member(1), _member(2, enterprise_id="E0001")])

    assert report.enterprise_unconfigured and report.created == 0
    assert not world.items()


async def test_an_enterprise_workspace_keys_accounts_in_its_enterprise() -> None:
    world = World(source=None, enterprise_id="E0001")
    world.policy = replace(world.policy, tenant="E0001")

    report = await world.run([_member(1, enterprise_id="E0001"), _member(2, enterprise_id="E0002")], source=None)

    assert (report.created, report.skipped_other_tenant) == (1, 1)
    read = await world.people.accounts_in(Platform.SLACK, "E0001", max_items=10)
    assert [state.account.account_id for state in read.data or ()] == ["U0001"]


async def test_more_stored_accounts_than_expected_fail_the_run_whole() -> None:
    world = World(source=None)
    await world.run([_member(1), _member(2)], source=None)
    bounded = World(source=None, max_accounts=1)
    bounded.records, bounded.people = world.records, world.people

    result = await bounded.run_result(FakeMembers([_member(1), _member(2)]), source=None)

    assert result.error_code == ErrorCode.PEOPLE_ACCOUNTS_LIMIT_EXCEEDED


async def test_a_listing_that_would_hold_more_accounts_than_expected_fails_before_any_write() -> None:
    world = World(source=None, max_accounts=1)

    result = await world.run_result(FakeMembers([_member(1), _member(2), _member(3, bot=True)]), source=None)

    assert result.error_code == ErrorCode.PEOPLE_ACCOUNTS_LIMIT_EXCEEDED
    assert world.items() == []


async def test_the_job_audits_as_its_machine_actor() -> None:
    world = World()
    await world.seed(1)
    seeded = len(world.audit.events)

    await world.run([_member(1)])

    (event,) = world.audit.events[seeded:]
    assert event.actor.subject == f"job:{SLACK_IMPORT_JOB}"


@pytest.mark.parametrize(("notice", "due"), [(False, 0), (True, 1)])
async def test_an_sso_email_link_writes_its_due_notice_only_while_notices_are_on(notice: bool, due: int) -> None:
    world = World(notice=notice)
    await world.seed(1)

    report = await world.run([_member(1)])

    assert report.linked == 1
    listed = (await world.people.due_link_notices(10)).data or ()
    assert len(listed) == due
    assert all(n.by is NoticeBy.IMPORT and n.account == Account.slack(TEAM, "U0001") for n in listed)
