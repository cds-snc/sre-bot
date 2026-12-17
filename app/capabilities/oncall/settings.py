"""On-call settings: the [oncall] table of the configuration files."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class OnCallSettings(ConfigurationSlice):
    """Keys of [oncall]: managed_overrides, override_retention_days, and the handover post's keys.

    ``managed_overrides`` is the rotation kinds' switch (decisions/managed-content.md Migration): off,
    the rotations source reads no stored override. It takes a deploy to change.
    """

    model_config = SettingsConfigDict(toml_table_header=("oncall",), env_prefix="ONCALL__")

    # TODO(TASK-178.3): the kinds' runtime flag replaces this switch, which becomes the flag's default.
    managed_overrides: bool = Field(
        default=False,
        description="Apply the swaps stored as rotation overrides when answering who is on a self-managed rotation.",
    )
    override_retention_days: int = Field(
        default=90,
        ge=1,
        le=3650,
        description="Days a rotation override is kept after its shift ends, as long as its audit events.",
    )
    # Under the claim's one-hour life ([coordination] record_ttl_seconds), so a late tick never posts twice.
    handover_post_grace_minutes: int = Field(
        default=30,
        ge=5,
        le=55,
        description="Minutes after a handover its post may still go out; a handover missed for longer is skipped.",
    )
    handover_post_lease_seconds: int = Field(
        default=120,
        ge=10,
        le=280,
        description="Longest hold of the handover post job's lease, so one replica runs each five-minute tick.",
    )
    failure_notice_channel: str = Field(
        default="",
        pattern=r"^([CG][A-Z0-9]{8,})?$",
        description="Slack channel id told when a handover post cannot be delivered; empty logs only.",
    )
    failure_notice_group: str = Field(
        default="",
        pattern=r"^(S[A-Z0-9]{8,})?$",
        description="Slack user group id mentioned in that notice, such as the bot's administrators; empty mentions nobody.",
    )


@lru_cache(maxsize=1)
def get_oncall_settings() -> OnCallSettings:
    """Return the process-wide [oncall] slice."""
    return OnCallSettings()
