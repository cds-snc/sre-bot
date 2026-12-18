"""Scheduler settings slice: the [scheduler] table of the configuration files.

The scheduler is a host capability (decisions/reliability.md): [scheduler]
enabled decides whether scheduled jobs start on this deployment, so the run
switch is a configuration-file key, never the environment name.
"""

from functools import lru_cache
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class SchedulerSettings(ConfigurationSlice):
    """Whether scheduled jobs run, the shared default for Tier-2 singleton jobs, and their hold margin."""

    model_config = SettingsConfigDict(toml_table_header=("scheduler",), env_prefix="SCHEDULER__")

    enabled: bool = Field(default=False, description="Start the scheduled jobs on this deployment.")
    default_tier2_lease_ttl_seconds: int = Field(
        default=1800, description="Lease time-to-live of a Tier-2 singleton job across replicas, in seconds."
    )
    lease_hold_margin_seconds: int = Field(
        default=5,
        ge=0,
        description=(
            "Seconds a Tier-2 lease's minimum hold stops short of the job's interval: the hold is"
            " min(lease TTL, interval - margin), covering whole-second expiry, the scheduler's poll"
            " and clock skew between replicas."
        ),
    )
    due_check_seconds: int = Field(
        default=60,
        ge=1,
        description=(
            "Seconds between due checks of a Tier-2 interval job whose interval is longer: such a job"
            " runs when its interval less lease_hold_margin_seconds has passed since the fleet's last"
            " start, recorded in the coordination store, so a deploy neither restarts its count nor runs"
            " it again."
        ),
    )

    @model_validator(mode="after")
    def _margin_under_due_check(self) -> Self:
        if self.lease_hold_margin_seconds >= self.due_check_seconds:
            raise ValueError(
                f"lease_hold_margin_seconds {self.lease_hold_margin_seconds} must be under due_check_seconds "
                f"{self.due_check_seconds}: the margin is how early a due job may start"
            )
        return self


@lru_cache(maxsize=1)
def get_scheduler_settings() -> SchedulerSettings:
    """Singleton provider for scheduler settings."""
    return SchedulerSettings()
