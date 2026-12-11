"""Cloud accounts settings: the [cloud_accounts] table of the configuration files."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class CloudAccountsSettings(ConfigurationSlice):
    """Keys of [cloud_accounts]: max_groups, max_accounts.

    The bounds cap one read; past either, the read fails whole (decisions/cloud-portability.md,
    whole-table reads), so a list is never silently cut short.
    """

    model_config = SettingsConfigDict(toml_table_header=("cloud_accounts",), env_prefix="CLOUD_ACCOUNTS__")

    max_groups: int = Field(default=200, ge=1, description="Most account groups one read may walk.")
    max_accounts: int = Field(default=1000, ge=1, description="Most accounts one read may list, whatever their state.")


@lru_cache(maxsize=1)
def get_cloud_accounts_settings() -> CloudAccountsSettings:
    """Return the process-wide [cloud_accounts] slice."""
    return CloudAccountsSettings()
