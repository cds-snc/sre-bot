"""The SNS sender-account floor: which AWS accounts' topics may subscribe a webhook and send to it.

A signed SNS message proves only that AWS signed it, and any AWS account can sign for its own
topic, so the account inside the ``TopicArn`` is checked against the organisation's sender
accounts (decisions/security.md Webhooks; AWS: reject a message with an unexpected TopicArn). A
subscription from an unlisted account is always refused; a notification is reported in
``report_only`` and refused in ``enforce``. An instance's own ``topic_arns`` stays the end state.

The sender accounts are the configured list plus, when account groups are configured, a
``SenderSnapshot`` of the organisation's accounts that counts until its maximum age.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

from capabilities.webhooks.domain.observation import checked_topic_arn


class SnsSenderMode(StrEnum):
    """What a notification from an unlisted account gets: reported and delivered, or refused."""

    REPORT_ONLY = "report_only"
    ENFORCE = "enforce"


class SenderVerdict(StrEnum):
    """The floor's answer for one message: a listed sender, an unlisted one reported, or refused."""

    LISTED = "listed"
    REPORTED = "reported"
    REFUSED = "refused"


def topic_account(topic_arn: object, max_chars: int) -> str | None:
    """The 12-digit account of a well-formed SNS topic ARN within ``max_chars``; None otherwise."""
    checked = checked_topic_arn(topic_arn, max_chars)
    return checked.split(":")[4] if checked is not None else None


@dataclass(frozen=True, slots=True)
class SnsSenderPolicy:
    """The sender accounts and the notification mode."""

    accounts: frozenset[str]
    mode: SnsSenderMode
    max_topic_arn_chars: int

    def including(self, accounts: frozenset[str]) -> SnsSenderPolicy:
        """This policy with ``accounts`` added to its list."""
        return replace(self, accounts=self.accounts | accounts)

    def account(self, topic_arn: object) -> str | None:
        """The account of ``topic_arn``, or None when it is not a topic ARN."""
        return topic_account(topic_arn, self.max_topic_arn_chars)

    def _listed(self, topic_arn: object) -> bool:
        account = self.account(topic_arn)
        return account is not None and account in self.accounts

    def subscription(self, topic_arn: object) -> SenderVerdict:
        """LISTED for a listed account; REFUSED otherwise, in every mode and with an empty list."""
        return SenderVerdict.LISTED if self._listed(topic_arn) else SenderVerdict.REFUSED

    def notification(self, topic_arn: object) -> SenderVerdict:
        """LISTED for a listed account; otherwise REPORTED in report_only and REFUSED in enforce."""
        if self._listed(topic_arn):
            return SenderVerdict.LISTED
        return SenderVerdict.REPORTED if self.mode is SnsSenderMode.REPORT_ONLY else SenderVerdict.REFUSED


@dataclass(frozen=True, slots=True)
class SenderSnapshot:
    """The organisation's sender accounts as last read, and when that read started."""

    accounts: frozenset[str]
    read_at: datetime

    def fresh(self, now: datetime, max_age: timedelta) -> bool:
        """True until the snapshot is older than ``max_age``."""
        return now - self.read_at <= max_age
