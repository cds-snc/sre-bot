"""Managed content settings: the [managed_content] table of the configuration files."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class ManagedContentSettings(ConfigurationSlice):
    """Keys of [managed_content]: versioned_table_name, expiring_table_name, write_attempts.

    A kind's retention picks its table (decisions/managed-content.md): kinds kept by version count
    in the versioned table, kinds with a time-based expiry in the expiring one.
    """

    model_config = SettingsConfigDict(toml_table_header=("managed_content",), env_prefix="MANAGED_CONTENT__")

    versioned_table_name: str = Field(
        default="sre_bot_managed_content",
        min_length=1,
        description="Record table holding the versions of kinds kept by version count.",
    )
    expiring_table_name: str = Field(
        default="sre_bot_managed_content_expiring",
        min_length=1,
        description="Record table holding the versions of kinds with a time-based expiry.",
    )
    write_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Reads and re-checks of a write that named no version before it answers WRITE_CONFLICT.",
    )


@lru_cache(maxsize=1)
def get_managed_content_settings() -> ManagedContentSettings:
    """Return the process-wide [managed_content] slice."""
    return ManagedContentSettings()
