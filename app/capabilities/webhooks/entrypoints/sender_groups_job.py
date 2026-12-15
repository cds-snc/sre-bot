"""The sender-groups refresh: reads the organisation's sender accounts for the SNS sender floor.

A Tier-1 interval job that runs once at start: every replica keeps its own snapshot, so every
replica reads, and reads at once after a deploy (decisions/reliability.md, per-replica read caches). The plugin registers it only when
``[webhooks] sns_sender_account_groups`` lists a group. A good read replaces the snapshot; a failed
one keeps the last good snapshot until its maximum age, then the configured list stands alone.

Each run logs one ``webhook_sns_sender_groups_refresh`` line: ``outcome`` (``ok``, ``unauthorized``,
``failed``, or ``stale`` when the run dropped a snapshot past its age), ``account_count`` (the
organisation accounts the floor adds after the run) and ``error_code``; never an account or group id.
"""

from collections.abc import Callable
from datetime import UTC, datetime

import structlog

from capabilities.cloud_accounts.api import CloudAccounts, get_cloud_accounts
from capabilities.webhooks.domain.sns_senders import SenderSnapshot
from capabilities.webhooks.service import SENDER_SNAPSHOTS, SenderSnapshots
from capabilities.webhooks.settings import WebhooksSettings, get_webhooks_settings
from contracts.operations import OperationStatus

logger = structlog.get_logger()


def refresh_sender_groups(
    source: CloudAccounts,
    snapshots: SenderSnapshots,
    settings: WebhooksSettings,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    """Read the configured groups once, keep or drop the snapshot, and log the outcome.

    The snapshot's age counts from before the read, so a slow read never makes it look newer.
    """
    started = clock()
    read = source.active_accounts(settings.sns_sender_account_groups, settings.sns_sender_excluded_account_groups)
    if read.is_success and read.data is not None:
        snapshots.keep(SenderSnapshot(read.data, started))
        logger.info("webhook_sns_sender_groups_refresh", outcome="ok", account_count=len(read.data))
        return

    outcome = "unauthorized" if read.status is OperationStatus.UNAUTHORIZED else "failed"
    kept = snapshots.latest
    if kept is not None and not kept.fresh(clock(), settings.sns_sender_groups_max_age):
        snapshots.drop()
        kept, outcome = None, "stale"
    logger.warning(
        "webhook_sns_sender_groups_refresh",
        outcome=outcome,
        account_count=len(kept.accounts) if kept is not None else 0,
        error_code=read.error_code,
    )


def run_sender_groups_refresh() -> None:
    """One run on the process snapshot; an unexpected exception reaches the scheduler's error boundary."""
    refresh_sender_groups(get_cloud_accounts(), SENDER_SNAPSHOTS, get_webhooks_settings())
