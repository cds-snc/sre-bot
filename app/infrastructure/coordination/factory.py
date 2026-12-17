"""Conditional-write store, lease store and per-use idempotency store providers."""

from functools import cache

import structlog

from contracts.coordination import ConditionalWriteStore, IdempotencyStore, LeaseStore, ReadFailurePolicy
from infrastructure.coordination.dynamodb import DynamoDBConditionalWriteStore
from infrastructure.coordination.settings import get_conditional_write_settings
from integrations.aws.client import get_aws_client

logger = structlog.get_logger().bind(component="coordination.factory")


def build_conditional_write_store(
    in_progress_ttl_seconds: int, *, record_ttl_seconds: int | None = None
) -> ConditionalWriteStore:
    """Build a non-singleton conditional-write store with a custom in-progress TTL, and record TTL if given."""
    settings = get_conditional_write_settings()
    dynamodb = get_aws_client("dynamodb")
    record_ttl = record_ttl_seconds if record_ttl_seconds is not None else settings.record_ttl_seconds
    logger.debug(
        "built_conditional_write_store",
        backend="dynamodb",
        in_progress_ttl_seconds=in_progress_ttl_seconds,
        record_ttl_seconds=record_ttl,
    )
    return DynamoDBConditionalWriteStore(
        dynamodb,
        table_name=settings.table_name,
        record_ttl_seconds=record_ttl,
        in_progress_ttl_seconds=in_progress_ttl_seconds,
    )


def build_idempotency_store(*, record_ttl_seconds: int, in_progress_ttl_seconds: int) -> IdempotencyStore:
    """Build a fail-closed idempotency store whose records live ``record_ttl_seconds``.

    For a caller whose dedup window differs from the shared store's, such as the queue
    consumer, whose claims must outlive a dead-letter replay.
    """
    store = build_conditional_write_store(in_progress_ttl_seconds, record_ttl_seconds=record_ttl_seconds)
    return IdempotencyStore(store, read_failure_policy=ReadFailurePolicy.FAIL_CLOSED)


def build_lease_store(in_progress_ttl_seconds: int) -> LeaseStore:
    """Build a fail-closed lease store whose lease TTL is in_progress_ttl_seconds."""
    return LeaseStore(
        build_conditional_write_store(in_progress_ttl_seconds=in_progress_ttl_seconds),
        read_failure_policy=ReadFailurePolicy.FAIL_CLOSED,
    )


@cache
def get_lease_store(ttl_seconds: int) -> LeaseStore:
    """Return a lease store singleton for the provided lease TTL."""
    return build_lease_store(in_progress_ttl_seconds=ttl_seconds)
