"""Integration tests for the link notice items on the in-memory records store and on DynamoDB (moto).

The table is created as terraform declares it. An sso_email link given a notice draft writes the
notice in its atomic write; recording a reader updates the notice's ``told`` map under its version
guard, so a second update from the version already read conflicts; closing deletes the item. The
assertions read the store's own listing and the raw items on both stores.
"""

import pytest

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.people.api import Account, Identity, IdentityProvider, Profile
from capabilities.people.domain import Delivery, LinkEvidence, LinkNoticeDraft, NoticeBy
from capabilities.people.store.items import NOTICE_PARTITION
from contracts.operations.codes import ErrorCode
from contracts.security import ActorKind, ActorReference
from tests.integration.capabilities.people.conftest import PeopleHarness

pytestmark = pytest.mark.integration

CALLER = AuditCaller(
    actor=ActorReference(kind=ActorKind.MACHINE, issuer="urn:sre-bot:test", subject="people-import"),
    surface=AuditSurface.JOB,
)
ALICE = Identity(IdentityProvider.GOOGLE, "C0123abc", "100000000000000000001")
SLACK_ALICE = Account.slack("T0001", "U0001")
EVIDENCE = LinkEvidence(account_key="account-key", identity_key="identity-key")


async def _linked_with_notice(harness: PeopleHarness) -> None:
    created = await harness.people.create_person(CALLER, ALICE, Profile(display_name="Alice"))
    assert created.data is not None
    await harness.people.create_account_claim(SLACK_ALICE)
    linked = await harness.people.link_sso_email(
        CALLER, created.data.id, SLACK_ALICE, EVIDENCE, notice=LinkNoticeDraft(NoticeBy.IMPORT)
    )
    assert linked.is_success, linked


async def test_a_link_with_a_draft_writes_its_notice_and_recording_and_closing_it_round_trip(harness: PeopleHarness) -> None:
    await _linked_with_notice(harness)
    listed = await harness.people.due_link_notices(10)
    assert listed.data is not None
    (notice,) = listed.data

    recorded = await harness.people.record_notice_reader(notice, "U0001", Delivery.SENT)
    assert recorded.is_success and recorded.data is not None
    reread = await harness.people.due_link_notices(10)
    assert reread.data is not None and reread.data[0].told == {"U0001": Delivery.SENT} and reread.data[0].version == 1

    closed = await harness.people.close_link_notice(recorded.data)

    assert closed.is_success
    assert [item for item in harness.items() if item["pk"] == NOTICE_PARTITION] == []


async def test_recording_from_a_stale_version_conflicts_and_changes_nothing(harness: PeopleHarness) -> None:
    await _linked_with_notice(harness)
    listed = await harness.people.due_link_notices(10)
    assert listed.data is not None
    (notice,) = listed.data
    await harness.people.record_notice_reader(notice, "U0001", Delivery.SENT)

    stale = await harness.people.record_notice_reader(notice, "U0002", Delivery.GONE)

    assert stale.error_code == ErrorCode.WRITE_CONFLICT
    reread = await harness.people.due_link_notices(10)
    assert reread.data is not None and reread.data[0].told == {"U0001": Delivery.SENT}
