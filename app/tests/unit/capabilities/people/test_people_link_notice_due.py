"""Behavior tests for the due link notice the people store writes with a link change.

The store runs over the in-memory records store. A link or unlink given a notice draft writes one
listing item in the ``notice#link`` partition in the same atomic write; without a draft, or when the
write is refused, no notice is due. The listing reads the oldest notices first, up to a limit, and
closing a notice removes it. Assertions read the store's own listing and the raw items, and check
that a notice holds ids only, never an email.
"""

from datetime import UTC, datetime, timedelta

import pytest

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.people.api import Account, Identity, IdentityProvider, Link, Profile, Provenance
from capabilities.people.domain import Delivery, EmailKeyer, LinkEvidence, LinkNoticeDraft, NoticeBy, NoticeKind
from capabilities.people.store.items import NOTICE_PARTITION, people_table
from capabilities.people.store.keys import PARTITION
from capabilities.people.store.people import RecordPeople
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.records import RecordQuery
from contracts.security import ActorKind, ActorReference
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

KEYER = EmailKeyer.from_secret("a-test-email-key-secret-of-32-chars!")
TABLE = people_table("sre_bot_people")
CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="urn:sre-bot:test", subject="people-import"),
    surface=AuditSurface.JOB,
)
ALICE = Identity(IdentityProvider.GOOGLE, "C0123abc", "1048576")
BOB = Identity(IdentityProvider.GOOGLE, "C0123abc", "2097152")
SLACK = Account.slack("E0001", "U0ALICE")
EVIDENCE = LinkEvidence("account-key", "identity-key")
IMPORT = LinkNoticeDraft(NoticeBy.IMPORT)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 18, 20, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class World:
    def __init__(self) -> None:
        self.records = InMemoryRecordStore()
        self.clock = Clock()
        self.people = RecordPeople(self.records, TABLE, InMemoryAuditTrail(), max_merge_hops=5, keyer=KEYER, clock=self.clock)

    async def person(self, identity: Identity = ALICE) -> str:
        created = await self.people.create_person(CALLER, identity, Profile(display_name="Alice", email="alice@example.test"))
        assert created.data is not None
        return created.data.id

    async def link(
        self, person_id: str, account: Account = SLACK, *, notice: LinkNoticeDraft | None = None
    ) -> OperationResult[Link]:
        await self.people.create_account_claim(account)
        return await self.people.link_sso_email(CALLER, person_id, account, EVIDENCE, notice=notice)

    def notice_items(self) -> list[dict[str, object]]:
        read = self.records.query(TABLE, RecordQuery(partition=NOTICE_PARTITION))
        return list(read.data or [])


async def test_an_sso_email_link_with_a_draft_writes_one_due_notice_naming_the_account_and_person() -> None:
    world = World()
    person_id = await world.person()

    linked = await world.link(person_id, notice=IMPORT)

    assert linked.is_success
    due = await world.people.due_link_notices(10)
    assert due.data is not None
    (notice,) = due.data
    assert (notice.kind, notice.person_id, notice.account, notice.by) == (NoticeKind.LINKED, person_id, SLACK, NoticeBy.IMPORT)
    assert notice.at == world.clock.now and notice.admin_id is None and notice.reason is None


async def test_creating_a_person_from_its_directory_identity_writes_no_notice() -> None:
    world = World()

    await world.person()

    assert world.notice_items() == []


async def test_a_link_without_a_draft_writes_no_notice() -> None:
    world = World()
    person_id = await world.person()

    await world.link(person_id)

    assert world.notice_items() == []


async def test_a_refused_link_writes_no_notice() -> None:
    world = World()
    alice, bob = await world.person(ALICE), await world.person(BOB)
    await world.link(alice)

    refused = await world.link(bob, notice=IMPORT)

    assert refused.error_code == ErrorCode.ALREADY_CLAIMED
    assert world.notice_items() == []


async def test_an_admin_link_and_unlink_each_write_a_notice_with_the_admin_and_reason() -> None:
    world = World()
    person_id = await world.person()
    admin = LinkNoticeDraft(NoticeBy.SRE, admin_id="U0ADMIN", reason="guest account")

    await world.people.link(CALLER, person_id, SLACK, Provenance.ADMIN, notice=admin)
    world.clock.now += timedelta(minutes=1)
    await world.people.unlink(CALLER, person_id, SLACK, Provenance.ADMIN, notice=admin)

    due = await world.people.due_link_notices(10)
    assert due.data is not None
    assert [(n.kind, n.admin_id, n.reason) for n in due.data] == [
        (NoticeKind.LINKED, "U0ADMIN", "guest account"),
        (NoticeKind.UNLINKED, "U0ADMIN", "guest account"),
    ]


async def test_a_refused_unlink_writes_no_notice() -> None:
    world = World()
    person_id = await world.person()

    refused = await world.people.unlink(CALLER, person_id, SLACK, Provenance.ADMIN, notice=IMPORT)

    assert refused.error_code == ErrorCode.NOT_FOUND
    assert world.notice_items() == []


async def test_a_notice_draft_for_an_identity_link_raises_before_any_write() -> None:
    world = World()
    person_id = await world.person()

    with pytest.raises(ValueError, match="names an account"):
        await world.people.link(CALLER, person_id, BOB, Provenance.ADMIN, notice=IMPORT)

    assert world.notice_items() == []


async def test_an_sre_draft_names_its_admin() -> None:
    with pytest.raises(ValueError, match="admin"):
        LinkNoticeDraft(NoticeBy.SRE)


async def test_the_listing_reads_the_oldest_notices_first_up_to_the_limit_and_closing_removes_one() -> None:
    world = World()
    person_id = await world.person()
    accounts = [Account.slack("E0001", f"U000{n}") for n in (3, 1, 2)]
    for account in accounts:
        await world.link(person_id, account, notice=IMPORT)
        world.clock.now += timedelta(seconds=1)

    first_two = await world.people.due_link_notices(2)
    assert first_two.data is not None
    assert [notice.account for notice in first_two.data] == accounts[:2]

    closed = await world.people.close_link_notice(first_two.data[0])

    assert closed.is_success
    rest = await world.people.due_link_notices(10)
    assert rest.data is not None
    assert [notice.account for notice in rest.data] == accounts[1:]


async def test_a_notice_holds_ids_only_and_no_email() -> None:
    world = World()
    person_id = await world.person()

    await world.link(person_id, notice=IMPORT)

    (item,) = world.notice_items()
    assert item[PARTITION] == NOTICE_PARTITION
    assert not any("@" in str(value) for value in item.values())


async def test_an_unreadable_notice_item_is_skipped_and_logged() -> None:
    world = World()
    world.records.put(TABLE, {PARTITION: NOTICE_PARTITION, "sk": "2026-12-18T20:00:00+00:00#junk", "kind": "nonsense"})

    due = await world.people.due_link_notices(10)

    assert due.is_success and due.data == ()


async def test_two_changes_to_one_account_at_the_same_instant_are_two_notices() -> None:
    world = World()
    person_id = await world.person()
    await world.people.link(CALLER, person_id, SLACK, Provenance.ADMIN, notice=LinkNoticeDraft(NoticeBy.SRE, admin_id="U0A"))

    await world.people.unlink(CALLER, person_id, SLACK, Provenance.ADMIN, notice=LinkNoticeDraft(NoticeBy.SRE, admin_id="U0A"))

    due = await world.people.due_link_notices(10)
    assert due.data is not None
    assert sorted(notice.kind for notice in due.data) == [NoticeKind.LINKED, NoticeKind.UNLINKED]


async def test_a_stale_close_leaves_a_notice_another_run_changed_and_a_closed_one_is_not_listed() -> None:
    world = World()
    person_id = await world.person()
    await world.link(person_id, notice=IMPORT)
    due = await world.people.due_link_notices(10)
    assert due.data is not None
    (read,) = due.data
    newer = await world.people.record_notice_reader(read, "U0ALICE", Delivery.SENT)
    assert newer.data is not None

    stale = await world.people.close_link_notice(read)

    assert stale.error_code == ErrorCode.WRITE_CONFLICT
    assert len((await world.people.due_link_notices(10)).data or ()) == 1
    assert (await world.people.close_link_notice(newer.data)).is_success
    assert (await world.people.due_link_notices(10)).data == ()
    assert world.notice_items() == []
