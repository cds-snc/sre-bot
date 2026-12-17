"""People settings: the [people] table of the configuration files."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class PeopleSettings(ConfigurationSlice):
    """Keys of [people]: table_name, max_merge_hops."""

    model_config = SettingsConfigDict(toml_table_header=("people",), env_prefix="PEOPLE__")

    table_name: str = Field(
        default="sre_bot_people",
        min_length=1,
        description="Record table holding people, their identity and account claims and their links.",
    )
    max_merge_hops: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Most merged-into tombstones a lookup follows to reach the surviving person before it reports the record unreadable.",
    )


@lru_cache(maxsize=1)
def get_people_settings() -> PeopleSettings:
    """Return the process-wide [people] slice."""
    return PeopleSettings()
