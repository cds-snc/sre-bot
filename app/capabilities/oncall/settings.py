"""On-call settings: the [oncall] table of the configuration files."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class OnCallSettings(ConfigurationSlice):
    """Keys of [oncall]: managed_overrides, override_retention_days.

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


@lru_cache(maxsize=1)
def get_oncall_settings() -> OnCallSettings:
    """Return the process-wide [oncall] slice."""
    return OnCallSettings()
