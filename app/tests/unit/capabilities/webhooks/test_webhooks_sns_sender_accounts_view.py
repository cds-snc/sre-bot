"""Unit tests for the SNS sender floor's effective list: the configured accounts plus a fresh organisation snapshot.

The view is built over the [webhooks] slice (temporary files) and a snapshot holder the test fills, with a
clock the test moves. Each floor caller (the legacy check, the handler re-check, the pipeline protocol, the
processor) is built first and the snapshot changed afterwards, so a caller that captured the list when it
was built fails. The legacy functions read the process holder, emptied around every test by the package
conftest.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from capabilities.webhooks.api import SenderVerdict, check_sns_sender, sns_sender_listed
from capabilities.webhooks.domain.inbox import ProtocolDelivery, Rejection, RejectReason
from capabilities.webhooks.domain.sns_senders import SenderSnapshot
from capabilities.webhooks.entrypoints.http_aws_sns import AwsSnsProtocol
from capabilities.webhooks.service import SENDER_SNAPSHOTS, SenderAccounts, SenderSnapshots
from capabilities.webhooks.settings import get_webhooks_settings
from contracts.operations import OperationResult
from tests.unit.capabilities.webhooks.conftest import install_webhooks_files, kind_document
from tests.unit.capabilities.webhooks.processor_fakes import delivery, instance, world
from tests.unit.capabilities.webhooks.sns_signing import SENT_AT, StaticCertificates, encoded, signed_message

pytestmark = pytest.mark.unit

CONFIGURED = "1" * 12
ORGANISATION = "2" * 12
SANDBOX = "3" * 12
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
CONFIRMATION = "SubscriptionConfirmation"


def _topic(account: str) -> str:
    return f"arn:aws:sns:ca-central-1:{account}:alerts"


@pytest.fixture(autouse=True)
def _enforced(tmp_path: Path) -> None:
    install_webhooks_files(
        tmp_path,
        base=(
            f'[webhooks]\nsns_sender_accounts = ["{CONFIGURED}"]\nsns_sender_account_mode = "enforce"\n'
            "sns_sender_groups_max_age_minutes = 60\n"
        ),
    )


def _snapshot(*accounts: str, read_at: datetime = NOW) -> SenderSnapshot:
    return SenderSnapshot(frozenset(accounts), read_at)


def _view(snapshots: SenderSnapshots, now: datetime = NOW) -> SenderAccounts:
    return SenderAccounts(get_webhooks_settings(), snapshots, clock=lambda: now)


def test_without_a_snapshot_the_effective_list_is_the_configured_list() -> None:
    assert _view(SenderSnapshots()).current() == get_webhooks_settings().sns_sender_policy()


def test_a_snapshot_adds_its_accounts_to_the_configured_list() -> None:
    snapshots = SenderSnapshots()
    view = _view(snapshots)

    snapshots.keep(_snapshot(ORGANISATION))

    assert view.current().accounts == {CONFIGURED, ORGANISATION}
    assert view.current().subscription(_topic(SANDBOX)) is SenderVerdict.REFUSED


@pytest.mark.parametrize(("age", "listed"), [(60, True), (61, False)])
def test_a_snapshot_counts_until_its_maximum_age_then_the_configured_list_stands_alone(age: int, listed: bool) -> None:
    """The view checks the age itself, so a refresh job that stopped running cannot extend a snapshot."""
    snapshots = SenderSnapshots()
    snapshots.keep(_snapshot(ORGANISATION))

    accounts = _view(snapshots, NOW + timedelta(minutes=age)).current().accounts

    assert CONFIGURED in accounts
    assert (ORGANISATION in accounts) is listed


def test_the_legacy_check_and_the_handler_recheck_read_the_process_snapshot() -> None:
    before = (check_sns_sender(CONFIRMATION, _topic(ORGANISATION), "ref-1").verdict, sns_sender_listed(_topic(ORGANISATION)))

    SENDER_SNAPSHOTS.keep(_snapshot(ORGANISATION, read_at=datetime.now(UTC)))

    assert before == (SenderVerdict.REFUSED, False)
    assert check_sns_sender(CONFIRMATION, _topic(ORGANISATION), "ref-1").verdict is SenderVerdict.LISTED
    assert sns_sender_listed(_topic(ORGANISATION))
    assert not sns_sender_listed(_topic(SANDBOX))


async def test_the_pipeline_protocol_reads_the_view_on_each_message() -> None:
    snapshots = SenderSnapshots()
    protocol = AwsSnsProtocol(
        StaticCertificates(), get_webhooks_settings(), _view(snapshots), clock=lambda: SENT_AT + timedelta(minutes=1)
    )
    body = encoded(signed_message(topic=_topic(ORGANISATION)))

    before = await protocol.decode(body, {}, instance(topic_arns=()))
    snapshots.keep(_snapshot(ORGANISATION))
    after = await protocol.decode(body, {}, instance(topic_arns=()))

    assert before == Rejection(RejectReason.UNAUTHENTIC)
    assert isinstance(after, ProtocolDelivery)


async def test_the_processor_reads_the_view_before_each_handler_run() -> None:
    class Handler:
        handler_id = "leak.revoke"
        calls = 0

        async def handle(self, event: Any, context: Any) -> OperationResult[None]:
            self.calls += 1
            return OperationResult.success()

    handler = Handler()
    snapshots = SenderSnapshots()
    wording = {"en-US": "A key leaked", "fr-FR": "Une clé a fuité"}
    kind = kind_document(
        id="leak",
        handler=handler.handler_id,
        sensitive=True,
        links=None,
        alert=None,
        templates={"title": wording, "summary": {"en-US": "", "fr-FR": ""}},
    )
    made = world(
        instance_=instance(sender_kinds=("leak",), topic_arns=()),
        kinds=[kind],
        handlers={handler.handler_id: handler},
        senders=_view(snapshots),
    )
    document = {
        "TopicArn": _topic(ORGANISATION),
        "source": "aws.budgets",
        "detail": {"name": "b", "spent": 1, "url": "https://example.com", "message": "m"},
    }

    await made.processor.ingest(made.instances.instances["ref-1"], delivery("m-1", document=document))
    refused = handler.calls
    snapshots.keep(_snapshot(ORGANISATION))
    await made.processor.ingest(made.instances.instances["ref-1"], delivery("m-2", document=document))

    assert (refused, handler.calls) == (0, 1)
