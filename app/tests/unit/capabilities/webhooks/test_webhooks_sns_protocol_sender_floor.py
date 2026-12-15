"""Unit tests for the sender-account floor on the pipeline's aws_sns protocol.

Messages are signed with the test key that the static certificate port serves, so each one passes
the real signature check before the floor reads its ``TopicArn``. Each test writes the accounts and
mode it needs to the [webhooks] slice (the package conftest installs it from temporary files).
Unlisted senders are captured with structlog's ``capture_logs`` on the ``security_audit`` event the
legacy route also logs, since that event is what an analyst queries; the assertions check its
fields and that no URL, token or topic is among them. A refusal is ``UNAUTHENTIC`` (403) and
carries no SubscribeURL, so the processor has nothing to fetch.
"""

from datetime import timedelta
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from capabilities.webhooks.domain.inbox import ItemKind, ProtocolDelivery, Rejection, RejectReason
from capabilities.webhooks.domain.kinds import AuthTier, Owner, TeamConversation, WebhookInstance
from capabilities.webhooks.entrypoints.http_aws_sns import AwsSnsProtocol
from capabilities.webhooks.service import sns_sender_accounts
from capabilities.webhooks.settings import get_webhooks_settings
from contracts.workplace import WorkplaceSystem
from tests.unit.capabilities.webhooks.conftest import install_webhooks_files
from tests.unit.capabilities.webhooks.sns_signing import CERT_URL, SENT_AT, StaticCertificates, encoded, signed_message

pytestmark = pytest.mark.unit

LISTED = "1" * 12
UNLISTED = "2" * 12
SUBSCRIPTIONS = ["SubscriptionConfirmation", "UnsubscribeConfirmation"]


def _topic(account: str, name: str = "alerts") -> str:
    return f"arn:aws:sns:ca-central-1:{account}:{name}"


def _instance(topic_arns: tuple[str, ...] = ()) -> WebhookInstance:
    return WebhookInstance(
        instance_ref="ref-1",
        name="budgets",
        owner=Owner("sre", TeamConversation(WorkplaceSystem.SLACK, "T1", "C-TEAM")),
        auth_tier=AuthTier.LEGACY,
        protocol="aws_sns",
        sender_kinds=("budget-alert",),
        topic_arns=topic_arns,
    )


def _protocol(tmp_path: Path, mode: str = "report_only", certificates: StaticCertificates | None = None) -> AwsSnsProtocol:
    install_webhooks_files(tmp_path, base=f'[webhooks]\nsns_sender_accounts = ["{LISTED}"]\nsns_sender_account_mode = "{mode}"\n')
    return AwsSnsProtocol(
        certificates or StaticCertificates(),
        get_webhooks_settings(),
        sns_sender_accounts(),
        clock=lambda: SENT_AT + timedelta(minutes=1),
    )


def _unlisted_events(logs: list[dict]) -> list[dict]:
    return [entry for entry in logs if entry["event"] == "webhook_sns_sender_unlisted"]


@pytest.mark.parametrize("mode", ["report_only", "enforce"])
@pytest.mark.parametrize("message_type", SUBSCRIPTIONS)
async def test_a_subscription_change_from_an_unlisted_account_is_refused_in_both_modes(
    tmp_path: Path, mode: str, message_type: str
) -> None:
    """Under an empty topic_arns the refusal is a 403 with no SubscribeURL, and only the signing certificate was fetched."""
    certificates = StaticCertificates()
    protocol = _protocol(tmp_path, mode, certificates)

    decoded = await protocol.decode(encoded(signed_message(message_type, topic=_topic(UNLISTED))), {}, _instance())

    assert decoded == Rejection(RejectReason.UNAUTHENTIC)
    assert certificates.fetched == [CERT_URL]


@pytest.mark.parametrize("message_type", SUBSCRIPTIONS)
async def test_a_subscription_change_from_a_listed_account_decodes(tmp_path: Path, message_type: str) -> None:
    decoded = await _protocol(tmp_path, "enforce").decode(
        encoded(signed_message(message_type, topic=_topic(LISTED))), {}, _instance()
    )

    assert isinstance(decoded, ProtocolDelivery)
    assert decoded.kind in {ItemKind.SUBSCRIPTION_CONFIRMATION, ItemKind.UNSUBSCRIBE_CONFIRMATION}


async def test_an_unlisted_notification_is_reported_and_delivered_in_report_only(tmp_path: Path) -> None:
    with capture_logs() as logs:
        decoded = await _protocol(tmp_path, "report_only").decode(
            encoded(signed_message(topic=_topic(UNLISTED))), {}, _instance()
        )

    assert isinstance(decoded, ProtocolDelivery) and decoded.kind is ItemKind.EVENT
    assert [event["verdict"] for event in _unlisted_events(logs)] == ["reported"]


async def test_an_unlisted_notification_is_refused_in_enforce(tmp_path: Path) -> None:
    decoded = await _protocol(tmp_path, "enforce").decode(encoded(signed_message(topic=_topic(UNLISTED))), {}, _instance())

    assert decoded == Rejection(RejectReason.UNAUTHENTIC)


async def test_a_listed_notification_passes_without_an_event(tmp_path: Path) -> None:
    with capture_logs() as logs:
        decoded = await _protocol(tmp_path, "enforce").decode(encoded(signed_message(topic=_topic(LISTED))), {}, _instance())

    assert isinstance(decoded, ProtocolDelivery)
    assert _unlisted_events(logs) == []


@pytest.mark.parametrize("account", [LISTED, UNLISTED])
@pytest.mark.parametrize("message_type", ["Notification", *SUBSCRIPTIONS])
async def test_a_topic_allowlist_refuses_any_other_topic_listed_account_or_not(
    tmp_path: Path, account: str, message_type: str
) -> None:
    instance = _instance(topic_arns=(_topic(LISTED, "budgets"),))

    decoded = await _protocol(tmp_path).decode(encoded(signed_message(message_type, topic=_topic(account))), {}, instance)

    assert decoded == Rejection(RejectReason.UNAUTHENTIC)


@pytest.mark.parametrize("message_type", ["Notification", *SUBSCRIPTIONS])
async def test_a_topic_on_the_allowlist_passes_whatever_its_account(tmp_path: Path, message_type: str) -> None:
    """The instance's own topic_arns is the end state: the account list is only its fallback."""
    topic = _topic(UNLISTED)

    with capture_logs() as logs:
        decoded = await _protocol(tmp_path, "enforce").decode(
            encoded(signed_message(message_type, topic=topic)), {}, _instance(topic_arns=(topic,))
        )

    assert isinstance(decoded, ProtocolDelivery)
    assert _unlisted_events(logs) == []


async def test_an_unlisted_sender_is_one_security_audit_event_without_the_url_token_or_topic(tmp_path: Path) -> None:
    body = signed_message("SubscriptionConfirmation", topic=_topic(UNLISTED))

    with capture_logs() as logs:
        await _protocol(tmp_path, "enforce").decode(encoded(body), {}, _instance())

    [event] = _unlisted_events(logs)
    assert event["log_level"] == "warning"
    assert {key: event[key] for key in ("verdict", "message_class", "account", "instance_ref", "mode")} == {
        "verdict": "refused",
        "message_class": "subscription",
        "account": UNLISTED,
        "instance_ref": "ref-1",
        "mode": "enforce",
    }
    assert set(event) == {"event", "log_level", "verdict", "message_class", "account", "instance_ref", "mode"}
    assert not {body["SubscribeURL"], body["Token"], body["TopicArn"]} & {str(value) for value in event.values()}
