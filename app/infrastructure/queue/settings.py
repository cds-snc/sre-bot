"""Queue settings: the [queue] table of the configuration files."""

from functools import lru_cache
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice
from contracts.queue import MAX_RECEIVE_BATCH, MAX_WAIT_SECONDS


class QueueSettings(ConfigurationSlice):
    """The work queue, its outbox, the consumer host and the relay.

    Keys of [queue]:
        enabled: run the consumer host and the relay sweeper on every replica. Default: false.
        queue_name, dead_letter_queue_name: the SQS queues terraform/sqs.tf creates.
        outbox_table_name: the outbox table terraform/dynamodb.tf creates.
        visibility_timeout_seconds, max_receive_count, dead_letter_retention_seconds: copies of
            the terraform variables of the same meaning, kept equal by a test.
        wait_time_seconds: the long-poll wait of one receive (1 to 20).
        max_in_flight: handlers run at once per replica (1 to 10, one receive batch at most).
        shutdown_budget_seconds: the consumer's share of the shutdown window.
        dedup_ttl_seconds, dedup_margin_seconds: how long a handled message's claim is kept; at
            least the dead-letter retention plus the margin, so a replay is still deduplicated.
        relay_interval_seconds, relay_min_age_seconds, relay_batch_size: the outbox sweeper.
        outbox_stale_seconds: a pending entry older than this is reported once as stale.
        outbox_sent_ttl_seconds: how long a sent entry is kept before it expires.
    """

    model_config = SettingsConfigDict(toml_table_header=("queue",), env_prefix="QUEUE__")

    enabled: bool = Field(default=False, description="Run the consumer host and the relay sweeper; needs [scheduler] enabled")
    queue_name: str = Field(default="sre-bot-work", description="The work queue's name")
    dead_letter_queue_name: str = Field(default="sre-bot-work-dlq", description="The dead-letter queue's name")
    outbox_table_name: str = Field(default="sre_bot_outbox", description="The outbox table's name")
    visibility_timeout_seconds: int = Field(default=120, ge=1, description="The queue's visibility timeout")
    max_receive_count: int = Field(default=5, ge=1, description="Receives before a message moves to the DLQ")
    dead_letter_retention_seconds: int = Field(default=1_209_600, ge=60, description="The DLQ's retention")
    wait_time_seconds: int = Field(default=10, ge=1, le=MAX_WAIT_SECONDS, description="Long-poll wait")
    max_in_flight: int = Field(default=4, ge=1, le=MAX_RECEIVE_BATCH, description="Handlers at once per replica")
    shutdown_budget_seconds: int = Field(default=15, ge=1, description="Consumer shutdown budget")
    dedup_ttl_seconds: int = Field(default=1_296_000, ge=1, description="Lifetime of a handled message's claim")
    dedup_margin_seconds: int = Field(default=86_400, ge=0, description="Dedup window beyond the DLQ retention")
    relay_interval_seconds: int = Field(default=30, ge=1, description="Outbox sweeper interval")
    relay_min_age_seconds: int = Field(default=10, ge=0, description="Sweeper leaves younger entries to the flush")
    relay_batch_size: int = Field(default=25, ge=1, le=100, description="Entries sent per sweep")
    outbox_stale_seconds: int = Field(default=120, ge=1, description="Pending age reported as stale")
    outbox_sent_ttl_seconds: int = Field(default=604_800, ge=60, description="Lifetime of a sent entry")

    @model_validator(mode="after")
    def _windows_hold(self) -> Self:
        floor = self.dead_letter_retention_seconds + self.dedup_margin_seconds
        if self.dedup_ttl_seconds < floor:
            raise ValueError(
                f"dedup_ttl_seconds {self.dedup_ttl_seconds} is under dead_letter_retention_seconds plus "
                f"dedup_margin_seconds ({floor}): a replayed message would run twice"
            )
        if self.outbox_stale_seconds <= self.relay_min_age_seconds:
            raise ValueError("outbox_stale_seconds must exceed relay_min_age_seconds")
        return self


@lru_cache(maxsize=1)
def get_queue_settings() -> QueueSettings:
    """Singleton provider for queue settings."""
    return QueueSettings()
