"""Behaviour tests for resolving a Backstage caller to a person at the entry point, and linking it on first sight.

The resolver runs over the real people store on the in-memory records store and audit trail, with
a person imported from a Google identity whose email key the keyer wrote. Each test builds a caller
as the Authenticator would and asserts the person link it gets, what the store then holds and what
was audited or logged: a link only by sso_email to exactly one active identity of a confirmed
source, through the stored link afterwards, never moved, flagged when the token's email diverges, and a flagged link names no active person;
unresolved, never refused, when resolution is off or the records fail; an unmatched account tried
again only after the retry window. A clock stub moves time; nothing sleeps.
"""

import asyncio
import dataclasses
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditOutcome, AuditSurface, job_caller
from capabilities.people.api import Account, Identity, IdentityProvider, Platform, Profile, Provenance
from capabilities.people.domain import EmailKeyer, FlagReason, NoticeBy, PersonStatus, SsoEmailSource
from capabilities.people.service import BackstageCallerResolver, CallerLinkPolicy
from capabilities.people.settings import ImportMode, PeopleSettings
from capabilities.people.store.items import people_table
from capabilities.people.store.keys import claim_key, person_key
from capabilities.people.store.people import RecordPeople
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.records import SetAttribute
from contracts.security import ActorKind, ActorReference, PersonLink, PersonLinkState, UnresolvedReason
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

KEYER = EmailKeyer.from_secret("a-test-email-key-secret-of-32-chars!")
TABLE = people_table(PeopleSettings.model_fields["table_name"].default)
GOOGLE = "C0123abc"
ISSUER = "https://backstage.example.test/api/auth"
ADDRESS = "203.0.113.7"
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
SOURCE = SsoEmailSource(
    platform=Platform.BACKSTAGE,
    tenant=ISSUER,
    idp=IdentityProvider.GOOGLE,
    idp_tenant=GOOGLE,
    allowed_domains=frozenset({"example.test"}),
    confirmed_on=date(2026, 12, 1),
)
IMPORT = job_caller("people_google_import")
ENTRY_POINT_ACTOR = ActorReference(ActorKind.MACHINE, "sre-bot", "entrypoint:backstage")


def _caller(subject: str = "user:default/ada", email: str | None = "ada@example.test", **fields: Any) -> ActorReference:
    return ActorReference(ActorKind.USER, ISSUER, subject, email, **fields)


def _account(subject: str = "user:default/ada") -> Account:
    return Account(Platform.BACKSTAGE.value, ISSUER, subject)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class World:
    """The store, audit trail, clock and resolver one test shares."""

    def __init__(self, *, mode: ImportMode = ImportMode.APPLY, keyer: EmailKeyer | None = KEYER, **policy: Any) -> None:
        self.records = InMemoryRecordStore()
        self.audit = InMemoryAuditTrail()
        self.clock = Clock()
        self.people = RecordPeople(self.records, TABLE, self.audit, max_merge_hops=5, keyer=keyer, clock=self.clock)
        self.policy = CallerLinkPolicy(
            mode=mode,
            sources=policy.pop("sources", {ISSUER: SOURCE}),
            reconfirm_days=365,
            retry_seconds=policy.pop("retry_seconds", 60),
            retry_max_entries=policy.pop("retry_max_entries", 100),
            notice=policy.pop("notice", False),
        )
        assert not policy
        self.resolver = BackstageCallerResolver(self.people, self.policy, clock=self.clock)

    async def person(self, n: int, email: str = "ada@example.test") -> str:
        identity = Identity(IdentityProvider.GOOGLE, GOOGLE, f"10000000000000000000{n}")
        created = await self.people.create_person(IMPORT, identity, Profile(display_name=f"Person {n}", email=email))
        assert created.is_success and created.data is not None
        return created.data.id

    async def resolve(self, actor: ActorReference | None = None) -> PersonLink:
        return await self.resolver.resolve(actor or _caller(), source_address=ADDRESS)

    def actions(self) -> list[str]:
        """What the entry point audited; the import's own events are left out."""
        return [event.action for event in self.audit.events if event.actor.subject == ENTRY_POINT_ACTOR.subject]

    def claim(self, account: Account | None = None) -> dict[str, Any] | None:
        read = self.records.get(TABLE, claim_key(account or _account()))
        return read.data if read.is_success else None


async def test_a_first_request_links_the_one_matching_active_person_and_audits_it_as_the_entry_point() -> None:
    world = World()
    ada = await world.person(1)

    link = await world.resolve()

    assert link == PersonLink.linked(ada)
    claim = world.claim()
    assert claim is not None and claim["person_id"] == ada and claim["provenance"] == Provenance.SSO_EMAIL.value
    assert not {"email", "display_name", "membership"} & set(claim)
    (event,) = [event for event in world.audit.events if event.actor == ENTRY_POINT_ACTOR]
    assert event.action == "people.link.create"
    assert (event.surface, event.source_address, event.outcome, event.reason) == (
        AuditSurface.API,
        ADDRESS,
        AuditOutcome.APPLIED,
        "sso_email",
    )


async def test_a_linked_caller_resolves_through_the_stored_link_without_another_write() -> None:
    world = World()
    ada = await world.person(1)
    await world.resolve()

    again = await world.resolve()

    assert again == PersonLink.linked(ada)
    assert world.actions() == ["people.link.create"]


async def test_resolution_off_leaves_every_caller_unresolved_and_writes_nothing() -> None:
    world = World(mode=ImportMode.OFF)
    await world.person(1)

    link = await world.resolve()

    assert link == PersonLink.unresolved(UnresolvedReason.DISABLED)
    assert world.claim() is None


async def test_without_an_email_key_secret_a_caller_is_unresolved_as_disabled() -> None:
    world = World(keyer=None)

    with capture_logs() as logs:
        first = await world.resolve()
        await world.resolve(_caller("user:default/bob", "bob@example.test"))

    assert first == PersonLink.unresolved(UnresolvedReason.DISABLED)
    assert [log["event"] for log in logs].count("people_caller_link_unconfigured") == 1


async def test_a_machine_caller_is_unlinked_without_a_lookup() -> None:
    world = World()
    await world.person(1)

    link = await world.resolve(ActorReference(ActorKind.MACHINE, "aws-sns", "arn:aws:sns:ca-central-1:000000000000:topic"))

    assert link == PersonLink.unlinked()
    assert world.claim() is None


@pytest.mark.parametrize(
    ("actor", "sources"),
    [
        (_caller(email="ada@other.test"), {ISSUER: SOURCE}),
        (_caller(email="jos\u00e9@example.test"), {ISSUER: SOURCE}),
        (_caller(email=None), {ISSUER: SOURCE}),
        (_caller(email_verified=False), {ISSUER: SOURCE}),
        (_caller(), {}),
        (_caller(), {ISSUER: dataclasses.replace(SOURCE, confirmed_on=date(2025, 12, 1))}),
    ],
    ids=["other-domain", "non-ascii", "no-email", "unverified-email", "no-source", "lapsed-source"],
)
async def test_a_caller_the_rule_does_not_allow_stays_unlinked_with_an_unlinked_claim(
    actor: ActorReference, sources: dict[str, SsoEmailSource]
) -> None:
    world = World(sources=sources)
    await world.person(1, email="ada@example.test")
    await world.person(2, email="ada@other.test")

    link = await world.resolve(actor)

    assert link == PersonLink.unlinked()
    claim = world.claim()
    assert claim is not None and "person_id" not in claim
    assert world.actions() == []


async def test_an_email_two_active_identities_share_links_neither() -> None:
    world = World()
    await world.person(1)
    await world.person(2)

    assert await world.resolve() == PersonLink.unlinked()


async def test_an_unmatched_account_is_decided_again_only_after_the_retry_window() -> None:
    world = World(retry_seconds=60)
    assert await world.resolve() == PersonLink.unlinked()
    ada = await world.person(1)

    within = await world.resolve()
    world.clock.now += timedelta(seconds=61)
    after = await world.resolve()

    assert (within, after) == (PersonLink.unlinked(), PersonLink.linked(ada))


async def test_the_retry_window_drops_its_oldest_account_when_full_and_warns_once() -> None:
    world = World(retry_max_entries=2)
    with capture_logs() as logs:
        for name in ("a", "b", "c", "d"):
            await world.resolve(_caller(f"user:default/{name}", f"{name}@example.test"))
    ada = await world.person(1, email="a@example.test")

    oldest_again = await world.resolve(_caller("user:default/a", "a@example.test"))

    assert oldest_again == PersonLink.linked(ada)
    assert [log["event"] for log in logs].count("people_caller_link_retry_full") == 1


async def test_concurrent_first_requests_make_one_claim_and_one_link() -> None:
    world = World()
    ada = await world.person(1)

    links = await asyncio.gather(*(world.resolve() for _ in range(5)))

    assert set(links) == {PersonLink.linked(ada)}
    applied = [e for e in world.audit.events if e.actor == ENTRY_POINT_ACTOR and e.outcome is AuditOutcome.APPLIED]
    assert len(applied) == 1


async def test_a_diverging_token_email_flags_the_link_once_and_names_no_active_person_while_flagged() -> None:
    world = World()
    ada = await world.person(1)
    await world.resolve()
    moved = _caller(email="ada.new@example.test")

    with capture_logs() as logs:
        first = await world.resolve(moved)
        second = await world.resolve(moved)

    assert first == second == PersonLink.linked(ada, flagged=True)
    assert first.active_person_id is None
    claim = world.claim()
    assert claim is not None and claim["flag_reason"] == FlagReason.EVIDENCE_DIVERGED.value and claim["person_id"] == ada
    assert world.actions() == ["people.link.create", "people.link.flag"]
    used = [log for log in logs if log["event"] == "people_flagged_link_used"]
    assert len(used) == 2
    assert all("ada" not in str(value) for log in logs for value in log.values())


async def test_a_flag_clears_when_the_token_email_agrees_again() -> None:
    world = World()
    ada = await world.person(1)
    await world.resolve()
    await world.resolve(_caller(email="ada.new@example.test"))

    link = await world.resolve()

    assert link == PersonLink.linked(ada) and link.active_person_id == ada
    claim = world.claim()
    assert claim is not None and "flag_reason" not in claim
    assert world.actions() == ["people.link.create", "people.link.flag", "people.link.unflag"]


async def test_a_link_whose_identity_no_longer_holds_the_token_email_is_flagged() -> None:
    world = World()
    ada = await world.person(1)
    await world.resolve()
    identity = Identity(IdentityProvider.GOOGLE, GOOGLE, "100000000000000000001")
    moved = KEYER.of("ada.moved@example.test")
    assert moved is not None
    world.records.update(TABLE, claim_key(identity), [SetAttribute("email_key", moved.value)])

    link = await world.resolve()

    assert link == PersonLink.linked(ada, flagged=True)
    claim = world.claim()
    assert claim is not None and claim["flag_reason"] == FlagReason.EVIDENCE_DIVERGED.value


async def test_a_second_active_identity_with_the_token_email_flags_the_link_as_ambiguous() -> None:
    world = World()
    ada = await world.person(1)
    await world.resolve()
    await world.person(2)

    link = await world.resolve()

    assert link == PersonLink.linked(ada, flagged=True)
    claim = world.claim()
    assert claim is not None and claim["flag_reason"] == FlagReason.AMBIGUOUS.value


async def test_a_link_to_an_identity_that_went_inactive_is_not_flagged() -> None:
    world = World()
    ada = await world.person(1)
    await world.resolve()
    identity = Identity(IdentityProvider.GOOGLE, GOOGLE, "100000000000000000001")
    world.records.update(TABLE, claim_key(identity), [SetAttribute("idp_active", False)])

    link = await world.resolve()

    assert link == PersonLink.linked(ada)
    claim = world.claim()
    assert claim is not None and "flag_reason" not in claim


async def test_a_link_to_a_person_record_that_no_longer_exists_is_unresolved_as_an_error() -> None:
    world = World()
    ada = await world.person(1)
    await world.resolve()
    world.records.delete(TABLE, person_key(ada))

    with capture_logs() as logs:
        link = await world.resolve()

    assert link == PersonLink.unresolved(UnresolvedReason.ERROR)
    assert any(log["event"] == "people_caller_link_failed" and log.get("step") == "person" for log in logs)


async def test_a_link_to_an_inactive_person_resolves_as_inactive() -> None:
    world = World()
    ada = await world.person(1)
    await world.resolve()
    world.records.update(TABLE, person_key(ada), [SetAttribute("status", PersonStatus.INACTIVE.value)])

    link = await world.resolve()

    assert link == PersonLink.inactive(ada)
    assert link.active_person_id is None


async def test_dry_run_decides_and_logs_the_verdict_but_writes_nothing() -> None:
    world = World(mode=ImportMode.DRY_RUN)
    await world.person(1)

    with capture_logs() as logs:
        link = await world.resolve()

    assert link == PersonLink.unlinked()
    assert world.claim() is None and world.actions() == []
    (decided,) = [log for log in logs if log["event"] == "people_caller_link_decided"]
    assert (decided["verdict"], decided["mode"]) == ("link", "dry_run")
    assert set(decided) <= {"event", "log_level", "verdict", "mode", "issuer"}


class FailingReads(InMemoryRecordStore):
    """A records store whose every read fails transiently."""

    def get(self, table: Any, key: dict[str, Any]) -> OperationResult:
        return OperationResult.transient_error("throttled", error_code=ErrorCode.RATE_LIMITED)


async def test_a_records_failure_leaves_the_caller_unresolved_as_an_error_and_logs_its_code_only() -> None:
    world = World()
    world.people = RecordPeople(FailingReads(), TABLE, world.audit, max_merge_hops=5, keyer=KEYER, clock=world.clock)
    resolver = BackstageCallerResolver(world.people, world.policy, clock=world.clock)

    with capture_logs() as logs:
        link = await resolver.resolve(_caller(), source_address=ADDRESS)

    assert link == PersonLink.unresolved(UnresolvedReason.ERROR)
    (failed,) = [log for log in logs if log["event"] == "people_caller_link_failed"]
    assert failed["error_code"] == ErrorCode.RATE_LIMITED
    assert "ada" not in str(failed)


async def test_an_existing_link_moves_the_last_seen_time_once_a_day() -> None:
    world = World()
    await world.person(1)
    await world.resolve()
    first_seen = (world.claim() or {})["seen_at"]

    await world.resolve()
    same_day = (world.claim() or {})["seen_at"]
    world.clock.now += timedelta(days=1)
    await world.resolve()
    next_day = (world.claim() or {})["seen_at"]

    assert first_seen == same_day != next_day


async def test_a_states_person_id_is_always_the_linked_holder() -> None:
    world = World()
    ada = await world.person(1)

    link = await world.resolve()

    assert link.state is PersonLinkState.LINKED and link.person_id == ada


@pytest.mark.parametrize(("notice", "due"), [(False, 0), (True, 1)])
async def test_a_first_request_link_writes_its_due_notice_only_while_notices_are_on(notice: bool, due: int) -> None:
    world = World(notice=notice)
    await world.person(1)

    await world.resolve()

    listed = (await world.people.due_link_notices(10)).data or ()
    assert len(listed) == due
    assert all(n.by is NoticeBy.BACKSTAGE and n.account == _account() for n in listed)
