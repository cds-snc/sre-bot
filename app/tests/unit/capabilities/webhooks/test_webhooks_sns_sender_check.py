"""Unit tests for the SNS sender check the legacy webhook route runs on each verified message.

The check reads the [webhooks] slice installed from temporary files (the package conftest), so each
test writes the accounts and mode it needs. Unlisted senders are logged on the ``security_audit``
logger, captured with structlog's ``capture_logs``; the assertions read the logged fields, since
that is what an analyst queries, and check that no URL token or SubscribeURL is among them.
"""

from pathlib import Path

import pytest
from structlog.testing import capture_logs

from capabilities.webhooks.api import SenderVerdict, check_sns_sender, forget_reported_sns_senders
from tests.unit.capabilities.webhooks.conftest import install_webhooks_files

pytestmark = pytest.mark.unit

LISTED = "1" * 12
UNLISTED = "2" * 12
CONFIRMATION = "SubscriptionConfirmation"
NOTIFICATION = "Notification"


def _topic(account: str) -> str:
    return f"arn:aws:sns:ca-central-1:{account}:alerts"


@pytest.fixture(autouse=True)
def _fresh_reports() -> None:
    forget_reported_sns_senders()


def _install(tmp_path: Path, mode: str = "report_only", accounts: tuple[str, ...] = (LISTED,), memory: int = 1000) -> None:
    listed = ", ".join(f'"{account}"' for account in accounts)
    install_webhooks_files(
        tmp_path,
        base=(
            "[webhooks]\n"
            f"sns_sender_accounts = [{listed}]\n"
            f'sns_sender_account_mode = "{mode}"\n'
            f"sns_unlisted_sender_memory = {memory}\n"
        ),
    )


def test_a_listed_sender_passes_silently(tmp_path: Path) -> None:
    _install(tmp_path)

    with capture_logs() as logs:
        check = check_sns_sender(CONFIRMATION, _topic(LISTED), "ref-1")

    assert check.verdict is SenderVerdict.LISTED
    assert not check.first_report
    assert logs == []


@pytest.mark.parametrize("mode", ["report_only", "enforce"])
@pytest.mark.parametrize("message_type", [CONFIRMATION, "UnsubscribeConfirmation"])
def test_an_unlisted_subscription_is_refused_in_both_modes(tmp_path: Path, mode: str, message_type: str) -> None:
    _install(tmp_path, mode=mode)

    check = check_sns_sender(message_type, _topic(UNLISTED), "ref-1")

    assert check.verdict is SenderVerdict.REFUSED


def test_an_empty_list_refuses_every_subscription(tmp_path: Path) -> None:
    _install(tmp_path, accounts=())

    assert check_sns_sender(CONFIRMATION, _topic(LISTED), "ref-1").verdict is SenderVerdict.REFUSED


def test_an_unlisted_notification_is_reported_in_report_only(tmp_path: Path) -> None:
    _install(tmp_path, mode="report_only")

    assert check_sns_sender(NOTIFICATION, _topic(UNLISTED), "ref-1").verdict is SenderVerdict.REPORTED


def test_an_unlisted_notification_is_refused_in_enforce(tmp_path: Path) -> None:
    _install(tmp_path, mode="enforce")

    assert check_sns_sender(NOTIFICATION, _topic(UNLISTED), "ref-1").verdict is SenderVerdict.REFUSED


def test_an_unlisted_sender_is_one_security_audit_event_without_the_url(tmp_path: Path) -> None:
    _install(tmp_path, mode="enforce")

    with capture_logs() as logs:
        check_sns_sender(CONFIRMATION, _topic(UNLISTED), "ref-1")

    [event] = logs
    assert event["event"] == "webhook_sns_sender_unlisted"
    assert event["log_level"] == "warning"
    assert {key: event[key] for key in ("verdict", "message_class", "account", "instance_ref", "mode")} == {
        "verdict": "refused",
        "message_class": "subscription",
        "account": UNLISTED,
        "instance_ref": "ref-1",
        "mode": "enforce",
    }
    assert not {"topic_arn", "subscribe_url", "webhook_id", "url"} & set(event)


def test_an_unreferenced_instance_is_logged_as_unreferenced(tmp_path: Path) -> None:
    _install(tmp_path)

    with capture_logs() as logs:
        check_sns_sender(NOTIFICATION, _topic(UNLISTED), None)

    assert logs[0]["instance_ref"] == "unreferenced"


def test_only_the_first_sighting_of_an_instance_and_account_is_a_first_report(tmp_path: Path) -> None:
    _install(tmp_path)

    first = check_sns_sender(NOTIFICATION, _topic(UNLISTED), "ref-1")
    again = check_sns_sender(NOTIFICATION, _topic(UNLISTED), "ref-1")
    other_instance = check_sns_sender(NOTIFICATION, _topic(UNLISTED), "ref-2")

    assert (first.first_report, again.first_report, other_instance.first_report) == (True, False, True)


def test_the_report_memory_forgets_the_oldest_pair_past_its_bound(tmp_path: Path) -> None:
    _install(tmp_path, memory=1)

    check_sns_sender(NOTIFICATION, _topic(UNLISTED), "ref-1")
    check_sns_sender(NOTIFICATION, _topic(UNLISTED), "ref-2")

    assert check_sns_sender(NOTIFICATION, _topic(UNLISTED), "ref-1").first_report


def test_a_malformed_topic_is_unlisted_and_logged_without_an_account(tmp_path: Path) -> None:
    _install(tmp_path)

    with capture_logs() as logs:
        check = check_sns_sender(NOTIFICATION, "not-an-arn", "ref-1")

    assert check.verdict is SenderVerdict.REPORTED
    assert check.account is None
    assert logs[0]["account"] is None
