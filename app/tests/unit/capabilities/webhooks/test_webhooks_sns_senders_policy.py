"""Unit tests for the SNS sender-account floor: which topics may subscribe a webhook and send to it.

The policy is pure: it reads the account from a well-formed topic ARN and compares it with the
configured accounts. Account ids are built at runtime so no test holds a whole account literal.
"""

import pytest

from capabilities.webhooks.domain.sns_senders import SenderVerdict, SnsSenderMode, SnsSenderPolicy, topic_account

pytestmark = pytest.mark.unit

LISTED = "1" * 12
UNLISTED = "2" * 12


def _topic(account: str, name: str = "alerts", region: str = "ca-central-1") -> str:
    return f"arn:aws:sns:{region}:{account}:{name}"


def _policy(mode: SnsSenderMode = SnsSenderMode.REPORT_ONLY, *accounts: str) -> SnsSenderPolicy:
    return SnsSenderPolicy(accounts=frozenset(accounts or (LISTED,)), mode=mode, max_topic_arn_chars=320)


def test_topic_account_reads_the_account_of_a_well_formed_topic() -> None:
    assert topic_account(_topic(LISTED), 320) == LISTED


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "arn:aws:sqs:ca-central-1:111111111111:alerts",
        "arn:aws:sns:ca-central-1:1111:alerts",
        "arn:aws:sns:ca-central-1:11111111111a:alerts",
        "arn:aws:sns:ca-central-1:111111111111",
        "https://sns.ca-central-1.amazonaws.com/",
    ],
)
def test_topic_account_is_none_for_anything_but_a_topic_arn(value: object) -> None:
    assert topic_account(value, 320) is None


def test_topic_account_is_none_past_the_length_bound() -> None:
    assert topic_account(_topic(LISTED, name="a" * 400), 320) is None


@pytest.mark.parametrize("mode", list(SnsSenderMode))
def test_a_listed_account_may_subscribe_in_every_mode(mode: SnsSenderMode) -> None:
    assert _policy(mode).subscription(_topic(LISTED)) is SenderVerdict.LISTED


@pytest.mark.parametrize("mode", list(SnsSenderMode))
def test_an_unlisted_account_is_refused_a_subscription_in_every_mode(mode: SnsSenderMode) -> None:
    assert _policy(mode).subscription(_topic(UNLISTED)) is SenderVerdict.REFUSED


def test_an_empty_list_refuses_every_subscription() -> None:
    policy = SnsSenderPolicy(accounts=frozenset(), mode=SnsSenderMode.REPORT_ONLY, max_topic_arn_chars=320)

    assert policy.subscription(_topic(LISTED)) is SenderVerdict.REFUSED


def test_a_malformed_topic_is_refused_a_subscription() -> None:
    assert _policy().subscription("not-an-arn") is SenderVerdict.REFUSED


def test_a_listed_notification_is_listed_in_every_mode() -> None:
    for mode in SnsSenderMode:
        assert _policy(mode).notification(_topic(LISTED)) is SenderVerdict.LISTED


def test_an_unlisted_notification_is_reported_in_report_only() -> None:
    assert _policy(SnsSenderMode.REPORT_ONLY).notification(_topic(UNLISTED)) is SenderVerdict.REPORTED


def test_an_unlisted_notification_is_refused_in_enforce() -> None:
    assert _policy(SnsSenderMode.ENFORCE).notification(_topic(UNLISTED)) is SenderVerdict.REFUSED


def test_a_malformed_notification_topic_follows_the_mode() -> None:
    assert _policy(SnsSenderMode.REPORT_ONLY).notification("") is SenderVerdict.REPORTED
    assert _policy(SnsSenderMode.ENFORCE).notification("") is SenderVerdict.REFUSED
