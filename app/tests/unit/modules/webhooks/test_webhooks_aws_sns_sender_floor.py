"""Unit tests for the SNS sender-account floor on the legacy webhook route's SNS handler.

The signature check is stubbed (``validate_sns_payload`` returns the payload), so each test exercises
only what follows a verified message: the account floor, the SubscribeURL rule and the fetch. The
[webhooks] slice is driven by WEBHOOKS__ environment variables over the ci files, the HTTP fetch by
``requests.get`` and the ops channel by ``log_ops_message``, all patched where the handler reads them;
the assertions read the returned result, the fetch arguments and the ops messages, since those are
what reach SNS, AWS and operators.
"""

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest

from capabilities.webhooks.api import forget_reported_sns_senders
from capabilities.webhooks.settings import get_webhooks_settings
from models.webhooks import AwsSnsPayload
from modules.webhooks import aws_sns

pytestmark = pytest.mark.unit

LISTED = "1" * 12
UNLISTED = "2" * 12
SNS_URL = "https://sns.ca-central-1.amazonaws.com/?Action=ConfirmSubscription&Token=t"


def _topic(account: str) -> str:
    return f"arn:aws:sns:ca-central-1:{account}:alerts"


@pytest.fixture(autouse=True)
def _floor(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("WEBHOOKS__SNS_SENDER_ACCOUNTS", f'["{LISTED}"]')
    monkeypatch.setenv("WEBHOOKS__SNS_FETCH_TIMEOUT_SECONDS", "2.5")
    get_webhooks_settings.cache_clear()
    forget_reported_sns_senders()
    with patch.object(aws_sns, "validate_sns_payload", side_effect=lambda payload, client: payload):
        yield
    get_webhooks_settings.cache_clear()


@pytest.fixture
def enforce(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBHOOKS__SNS_SENDER_ACCOUNT_MODE", "enforce")
    get_webhooks_settings.cache_clear()


@pytest.fixture
def fetch() -> Iterator[MagicMock]:
    with patch.object(aws_sns.requests, "get") as get:
        get.return_value = MagicMock(status_code=200, is_redirect=False)
        yield get


@pytest.fixture
def ops() -> Iterator[MagicMock]:
    with patch.object(aws_sns, "log_ops_message") as log_ops_message:
        yield log_ops_message


def _confirmation(account: str, url: str = SNS_URL) -> AwsSnsPayload:
    return AwsSnsPayload(Type="SubscriptionConfirmation", SubscribeURL=url, TopicArn=_topic(account))


def _notification(account: str, message: str = "disk full") -> AwsSnsPayload:
    return AwsSnsPayload(Type="Notification", Message=message, TopicArn=_topic(account))


@pytest.mark.parametrize("mode", ["report_only", "enforce"])
def test_an_unlisted_confirmation_is_refused_and_never_fetched(
    monkeypatch: pytest.MonkeyPatch, fetch: MagicMock, ops: MagicMock, mode: str
) -> None:
    monkeypatch.setenv("WEBHOOKS__SNS_SENDER_ACCOUNT_MODE", mode)
    get_webhooks_settings.cache_clear()

    result = aws_sns.process_aws_sns_payload(_confirmation(UNLISTED), MagicMock(), instance_ref="ref-1")

    assert result.refused
    assert result.sns_subscription is None
    fetch.assert_not_called()
    [message] = [call.args[0] for call in ops.call_args_list]
    assert UNLISTED in message
    assert "ref-1" in message
    assert "Token" not in message


def test_an_empty_list_refuses_every_confirmation(monkeypatch: pytest.MonkeyPatch, fetch: MagicMock, ops: MagicMock) -> None:
    monkeypatch.setenv("WEBHOOKS__SNS_SENDER_ACCOUNTS", "[]")
    get_webhooks_settings.cache_clear()

    result = aws_sns.process_aws_sns_payload(_confirmation(LISTED), MagicMock(), instance_ref="ref-1")

    assert result.refused
    fetch.assert_not_called()


def test_a_listed_confirmation_is_fetched_without_redirects_within_the_timeout(fetch: MagicMock, ops: MagicMock) -> None:
    result = aws_sns.process_aws_sns_payload(_confirmation(LISTED), MagicMock(), instance_ref="ref-1")

    assert (result.status, result.action, result.refused) == ("success", "log", False)
    assert result.sns_subscription == "confirmed"
    fetch.assert_called_once_with(SNS_URL, timeout=2.5, allow_redirects=False)
    [message] = [call.args[0] for call in ops.call_args_list]
    assert "ref-1" in message
    assert "Token" not in message


@pytest.mark.parametrize(
    "url",
    [
        "http://sns.ca-central-1.amazonaws.com/?Token=t",
        "https://example.com/?Token=t",
        "https://sns.ca-central-1.amazonaws.com.example.com/?Token=t",
        "https://user@sns.ca-central-1.amazonaws.com/?Token=t",
    ],
)
def test_a_listed_confirmation_off_the_sns_host_is_never_fetched(fetch: MagicMock, ops: MagicMock, url: str) -> None:
    result = aws_sns.process_aws_sns_payload(_confirmation(LISTED, url), MagicMock(), instance_ref="ref-1")

    assert result.status == "error"
    assert not result.refused
    assert result.sns_subscription is None
    fetch.assert_not_called()


@pytest.mark.parametrize("answer", [MagicMock(status_code=302, is_redirect=True), MagicMock(status_code=403, is_redirect=False)])
def test_a_confirmation_sns_did_not_accept_is_an_error(fetch: MagicMock, ops: MagicMock, answer: MagicMock) -> None:
    fetch.return_value = answer

    result = aws_sns.process_aws_sns_payload(_confirmation(LISTED), MagicMock(), instance_ref="ref-1")

    assert result.status == "error"
    assert result.sns_subscription is None


def test_a_failed_fetch_is_an_error(fetch: MagicMock, ops: MagicMock) -> None:
    fetch.side_effect = aws_sns.requests.ConnectionError("down")

    result = aws_sns.process_aws_sns_payload(_confirmation(LISTED), MagicMock(), instance_ref="ref-1")

    assert result.status == "error"
    assert result.sns_subscription is None


def test_a_listed_unsubscribe_is_recorded(fetch: MagicMock, ops: MagicMock) -> None:
    payload = AwsSnsPayload(Type="UnsubscribeConfirmation", SubscribeURL=SNS_URL, TopicArn=_topic(LISTED))

    result = aws_sns.process_aws_sns_payload(payload, MagicMock(), instance_ref="ref-1")

    assert (result.status, result.sns_subscription) == ("success", "unsubscribed")
    fetch.assert_not_called()
    [message] = [call.args[0] for call in ops.call_args_list]
    assert "ref-1" in message


def test_an_unlisted_unsubscribe_is_refused(fetch: MagicMock, ops: MagicMock) -> None:
    payload = AwsSnsPayload(Type="UnsubscribeConfirmation", SubscribeURL=SNS_URL, TopicArn=_topic(UNLISTED))

    result = aws_sns.process_aws_sns_payload(payload, MagicMock(), instance_ref="ref-1")

    assert result.refused


def test_an_unlisted_notification_is_delivered_and_reported_once_in_report_only(ops: MagicMock) -> None:
    with patch.object(aws_sns, "process_aws_notification_payload", return_value=[{"type": "divider"}]):
        first = aws_sns.process_aws_sns_payload(_notification(UNLISTED), MagicMock(), instance_ref="ref-1")
        second = aws_sns.process_aws_sns_payload(_notification(UNLISTED), MagicMock(), instance_ref="ref-1")

    assert (first.action, second.action) == ("post", "post")
    assert not first.refused
    [message] = [call.args[0] for call in ops.call_args_list]
    assert UNLISTED in message


@pytest.mark.usefixtures("enforce")
def test_an_unlisted_notification_is_refused_in_enforce(ops: MagicMock) -> None:
    with patch.object(aws_sns, "process_aws_notification_payload") as dispatch:
        result = aws_sns.process_aws_sns_payload(_notification(UNLISTED), MagicMock(), instance_ref="ref-1")

    assert result.refused
    dispatch.assert_not_called()


@pytest.mark.usefixtures("enforce")
def test_a_listed_notification_is_delivered_in_enforce(ops: MagicMock) -> None:
    with patch.object(aws_sns, "process_aws_notification_payload", return_value=[{"type": "divider"}]):
        result = aws_sns.process_aws_sns_payload(_notification(LISTED), MagicMock(), instance_ref="ref-1")

    assert (result.action, result.refused) == ("post", False)
    ops.assert_not_called()
