"""The host's queue wiring: handlers from plugins, the consumer host's run switch, the relay job.

``[queue] enabled`` is the run switch (decisions/reliability.md): off, no handler is collected,
nothing polls and no relay runs, while producers may already record outbox entries, which wait.
"""

from collections.abc import Callable

from structlog.stdlib import BoundLogger

from contracts.coordination import IdempotencyStore
from contracts.queue import QueueHandlerTable, QueueService, parse_message
from contracts.scheduler.registry import BackgroundJobRegistry
from infrastructure.queue.consumer import ConsumerHost, QueueBinding
from infrastructure.queue.relay import register_relay
from infrastructure.queue.settings import QueueSettings

WORK_QUEUE_BINDING = "work"


def start_queue_host(
    settings: QueueSettings,
    collect_handlers: Callable[[], QueueHandlerTable],
    queue: Callable[[], QueueService],
    claims: Callable[[], IdempotencyStore],
    logger: BoundLogger,
) -> ConsumerHost | None:
    """Start the consumer host on the work queue when the queue is enabled; None otherwise.

    ``collect_handlers``, ``queue`` and ``claims`` collect the plugins' handlers and build the
    work queue and the claim store; they are called only when the queue is enabled.
    """
    if not settings.enabled:
        logger.debug("queue_consumer_skipped", phase="queue", reason="queue_disabled")
        return None
    handlers = collect_handlers()
    binding = QueueBinding(
        name=WORK_QUEUE_BINDING,
        queue=queue(),
        parse=lambda body: parse_message(body, known_types=handlers.types()),
        handlers=handlers,
    )
    host = ConsumerHost(
        [binding],
        claims(),
        max_in_flight=settings.max_in_flight,
        wait_seconds=settings.wait_time_seconds,
        shutdown_budget_seconds=settings.shutdown_budget_seconds,
    )
    host.start()
    logger.info("queue_consumer_handlers", phase="queue", types=sorted(handlers.types()))
    return host


def register_queue_jobs(registry: BackgroundJobRegistry, settings: QueueSettings) -> None:
    """Register the outbox relay's sweeper when the queue is enabled."""
    if settings.enabled:
        register_relay(registry, settings)
