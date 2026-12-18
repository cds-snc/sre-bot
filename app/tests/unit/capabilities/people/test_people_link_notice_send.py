"""Behavior tests for the link notice sender: who is told, once, and what keeps a notice due.

The sender runs over the shared world (tests/unit/capabilities/people/link_notice_fakes.py): the
in-memory people store and a scripted Slack fake that records each message it accepted. Assertions read who was told, the run's counts and the
notices still due; a refusal is scripted per reader to show which outcome closes a notice and which
keeps it for the next run.
"""

from collections.abc import Iterator

import pytest
from structlog.testing import capture_logs

from capabilities.people import plugin
from capabilities.people.api import Account, Provenance
from capabilities.people.domain import Delivery, DeliveryFailure, FlagReason, LinkNoticeDraft, NoticeBy, SlackReader
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.unit.capabilities.people.link_notice_fakes import CALLER, EVIDENCE, World

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def catalogues() -> Iterator[None]:
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield
    reset_translation_service()


async def test_a_due_notice_is_sent_once_to_the_linked_account_and_closed() -> None:
    world = World()
    await world.link(await world.person(), "U0ALICE")

    first = await world.run()
    second = await world.run()

    assert world.slack.told() == ["U0ALICE"]
    assert (first.listed, first.sent, first.readers_sent, first.stopped) == (1, 1, 1, "none")
    assert (second.listed, second.sent) == (0, 0)
    assert await world.due() == 0


async def test_the_persons_other_slack_accounts_are_told_but_not_a_flagged_one_or_one_of_another_tenant() -> None:
    world = World()
    person_id = await world.person()
    await world.link(person_id, "U0OTHER", draft=None)
    flagged = await world.link(person_id, "U0FLAGGED", draft=None)
    await world.people.flag_link(CALLER, person_id, flagged, FlagReason.EVIDENCE_DIVERGED)
    await world.link(person_id, "U0ELSEWHERE", draft=None, tenant="E0OTHER")
    await world.link(person_id, "U0ALICE")

    report = await world.run()

    assert sorted(world.slack.told()) == ["U0ALICE", "U0OTHER"]
    assert (report.sent, report.readers_sent) == (1, 2)


async def test_a_run_handles_at_most_max_per_run_notices() -> None:
    world = World(max_per_run=2)
    person_id = await world.person()
    for n in range(3):
        await world.link(person_id, f"U000{n}", draft=None)
    for n in range(3):
        await world.people.unlink(CALLER, person_id, Account.slack("E0001", f"U000{n}"), Provenance.ADMIN, notice=_sre())

    report = await world.run()

    assert (report.listed, report.sent) == (2, 2)
    assert await world.due() == 1


async def test_a_reader_told_before_a_transient_failure_is_not_told_again_on_the_next_run() -> None:
    world = World()
    person_id = await world.person()
    await world.link(person_id, "U0OTHER", draft=None)
    await world.link(person_id, "U0ALICE")
    world.slack.refusals["U0OTHER"] = DeliveryFailure(Delivery.RETRY, "internal_error")

    first = await world.run()
    due_after_first = await world.due()
    world.slack.refusals.clear()
    second = await world.run()

    assert (first.retried, first.sent, due_after_first) == (1, 0, 1)
    assert sorted(world.slack.told()) == ["U0ALICE", "U0OTHER"]
    assert second.sent == 1
    assert await world.due() == 0


async def test_a_reader_slack_says_is_gone_closes_the_notice_as_undeliverable_and_warns() -> None:
    world = World()
    await world.link(await world.person(), "U0ALICE")
    world.slack.refusals["U0ALICE"] = DeliveryFailure(Delivery.GONE, "channel_not_found")

    with capture_logs() as logs:
        report = await world.run()

    assert (report.sent, report.undeliverable) == (0, 1)
    assert await world.due() == 0
    (warned,) = [log for log in logs if log["event"] == "people_link_notice_undeliverable"]
    assert (warned["log_level"], warned["slack_error"], warned["user_id"]) == ("warning", "channel_not_found", "U0ALICE")


@pytest.mark.parametrize(
    ("reader", "code"),
    [
        (SlackReader(user_id="U0ALICE", locale="en-US", deleted=True), "deleted"),
        (SlackReader(user_id="U0ALICE", locale="en-US", bot=True), "bot"),
        (DeliveryFailure(Delivery.GONE, "user_not_found"), "user_not_found"),
    ],
)
async def test_a_deleted_bot_or_unknown_reader_is_not_messaged_and_closes_as_undeliverable(
    reader: SlackReader | DeliveryFailure, code: str
) -> None:
    world = World()
    await world.link(await world.person(), "U0ALICE")
    world.slack.readers["U0ALICE"] = reader

    with capture_logs() as logs:
        report = await world.run()

    assert world.slack.sent == []
    assert report.undeliverable == 1 and await world.due() == 0
    assert [log["slack_error"] for log in logs if log["event"] == "people_link_notice_undeliverable"] == [code]


async def test_one_reader_told_and_another_gone_closes_the_notice_as_sent() -> None:
    world = World()
    person_id = await world.person()
    await world.link(person_id, "U0OTHER", draft=None)
    await world.link(person_id, "U0ALICE")
    world.slack.refusals["U0OTHER"] = DeliveryFailure(Delivery.GONE, "is_archived")

    report = await world.run()

    assert (report.sent, report.undeliverable, await world.due()) == (1, 0, 0)


async def test_a_transient_refusal_keeps_the_notice_due() -> None:
    world = World()
    await world.link(await world.person(), "U0ALICE")
    world.slack.refusals["U0ALICE"] = DeliveryFailure(Delivery.RETRY, "service_unavailable")

    report = await world.run()

    assert (report.sent, report.retried) == (0, 1)
    assert await world.due() == 1


async def test_a_rate_limit_stops_the_run_and_keeps_every_notice_due() -> None:
    world = World()
    await world.link(await world.person(1), "U0ALICE")
    await world.link(await world.person(2, name="Bob"), "U0BOB")
    world.slack.refusals["U0ALICE"] = DeliveryFailure(Delivery.RATE_LIMITED, "ratelimited")

    report = await world.run()

    assert report.stopped == "rate_limited"
    assert world.slack.sent == []
    assert await world.due() == 2


async def test_a_fault_of_the_bots_own_token_stops_the_run_names_the_code_and_keeps_the_notice_due() -> None:
    world = World()
    await world.link(await world.person(), "U0ALICE")
    world.slack.readers["U0ALICE"] = DeliveryFailure(Delivery.OPERATOR_FAULT, "missing_scope")

    report = await world.run()

    assert (report.stopped, report.slack_error) == ("operator_fault", "missing_scope")
    assert await world.due() == 1


async def test_a_backstage_link_waits_for_a_slack_account_and_is_told_through_it_once_linked() -> None:
    world = World()
    person_id = await world.person()
    backstage = Account("backstage", "https://backstage.example.test/api/auth", "user:default/alice")
    await world.people.create_account_claim(backstage)
    await world.people.link_sso_email(CALLER, person_id, backstage, EVIDENCE, notice=LinkNoticeDraft(NoticeBy.BACKSTAGE))

    waiting = await world.run()
    await world.link(person_id, "U0ALICE", draft=None)
    told = await world.run()

    assert (waiting.waiting_no_account, waiting.sent) == (1, 0)
    assert told.sent == 1
    assert world.slack.told() == ["U0ALICE"]
    assert "user:default/alice" in world.slack.sent[0][1]


def _sre() -> LinkNoticeDraft:
    return LinkNoticeDraft(NoticeBy.SRE, admin_id="U0ADMIN", reason="moved team")
