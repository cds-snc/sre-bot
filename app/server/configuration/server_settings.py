"""The host's own settings slice: the [server] table."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class ServerSettings(ConfigurationSlice):
    """Public address, startup-message channel and request body cap of the host."""

    model_config = SettingsConfigDict(toml_table_header=("server",), env_prefix="SERVER__")

    public_base_url: str = "http://127.0.0.1:8000"
    sre_test_channel_id: str = ""
    max_body_bytes: int = Field(
        default=524_288, ge=1, description="Largest request body on any route, in bytes; a route may cap lower."
    )


@lru_cache(maxsize=1)
def get_server_settings() -> ServerSettings:
    """Return the process-wide [server] slice."""
    return ServerSettings()
