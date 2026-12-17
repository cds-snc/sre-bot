"""The outbox relay's sweeper: sends the pending entries the after-commit flush missed.

A Tier-2 leased interval job (decisions/reliability.md, Background jobs) registered by the
host when ``[queue] enabled`` is true. It leaves entries younger than the minimum age to the
producer's own flush, and reports an entry pending past the stale threshold once, as the ERROR
event ``outbox_entry_stale`` the SRE Bot Errors alarm catches.
"""

from datetime import timedelta

import structlog

from contracts.queue import Outbox
from contracts.scheduler.registry import BackgroundJobRegistry
from infrastructure.queue.settings import QueueSettings

logger = structlog.get_logger(component="queue.relay")

RELAY_JOB = "queue_outbox_relay"


def sweep(outbox: Outbox, *, min_age_seconds: int, stale_seconds: int, batch_size: int) -> int:
    """Send up to ``batch_size`` pending entries older than ``min_age_seconds``; return how many were sent."""
    pending = outbox.pending(older_than_seconds=min_age_seconds, limit=batch_size)
    if not pending.is_success:
        logger.warning("outbox_sweep_failed", status=pending.status.value, reason=pending.message)
        return 0
    sent = 0
    for entry in pending.data or ():
        age = outbox.age_seconds(entry)
        if age >= stale_seconds and outbox.report_stale(entry).data is True:
            logger.error("outbox_entry_stale", entry_id=entry.message.id, message_type=entry.message.type, age_seconds=age)
        result = outbox.send(entry)
        if result.is_success and result.data:
            sent += 1
    if sent:
        logger.info("outbox_entries_relayed", count=sent)
    return sent


def register_relay(registry: BackgroundJobRegistry, settings: QueueSettings) -> None:
    """Register the sweeper as a leased interval job, resolving the outbox per run."""

    def run() -> None:
        with registry.service_scopes.create_scope() as resolver:
            sweep(
                resolver.get(Outbox),
                min_age_seconds=settings.relay_min_age_seconds,
                stale_seconds=settings.outbox_stale_seconds,
                batch_size=settings.relay_batch_size,
            )

    interval = timedelta(seconds=settings.relay_interval_seconds)
    registry.register_interval(job_name=RELAY_JOB, every=interval, job=run, lease_ttl=interval)
