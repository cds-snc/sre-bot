"""The host's own settings slice: the [server] table."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class ServerSettings(ConfigurationSlice):
    """Public address, startup-message channel, request body cap, inbound request id cap, validation error cap and Idempotency-Key bound of the host."""

    model_config = SettingsConfigDict(toml_table_header=("server",), env_prefix="SERVER__")

    public_base_url: str = "http://127.0.0.1:8000"
    sre_test_channel_id: str = ""
    max_body_bytes: int = Field(
        default=524_288, ge=1, description="Largest request body on any route, in bytes; a route may cap lower."
    )
    request_id_max_chars: int = Field(
        default=128,
        ge=16,
        le=255,
        description="Longest inbound X-Request-ID kept as the request id; a longer one is replaced.",
    )
    max_validation_errors: int = Field(
        default=20,
        ge=1,
        description="Most failures a 422 answer lists in its errors member; the rest are left out.",
    )
    idempotency_key_max_chars: int = Field(
        default=255,
        ge=16,
        le=1024,
        description="Longest Idempotency-Key a route accepts; a longer one is a 400.",
    )


@lru_cache(maxsize=1)
def get_server_settings() -> ServerSettings:
    """Return the process-wide [server] slice."""
    return ServerSettings()
