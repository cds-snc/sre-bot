"""Settings for the Notify API-key-leak handler: the [notify_api_key_leak] table."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class NotifyApiKeyLeakSettings(ConfigurationSlice):
    """Where the API-key-leak response posts and whom it mentions; the environment file chooses.

    The revocation and the post run inside the webhook inbox's processing deadline
    ([webhooks] inline_processing_deadline_seconds): together their bounds stay below it.
    """

    model_config = SettingsConfigDict(toml_table_header=("notify_api_key_leak",), env_prefix="NOTIFY_API_KEY_LEAK__")

    channel_id: str = ""
    oncall_group_id: str = ""
    revoke_timeout_seconds: float = Field(default=2.0, gt=0, description="Longest one revocation call takes, in seconds.")
    connect_retries: int = Field(
        default=0, ge=0, description="Retries of a connection to GC Notify that never opened; the inbox retries the rest."
    )
    post_timeout_seconds: int = Field(default=2, ge=1, description="Timeout of the announcement's Slack call, in seconds.")
    max_value_chars: int = Field(default=200, ge=1, description="Longest value from a report shown in an announcement.")


@lru_cache(maxsize=1)
def get_notify_api_key_leak_settings() -> NotifyApiKeyLeakSettings:
    """Return the process-wide [notify_api_key_leak] slice."""
    return NotifyApiKeyLeakSettings()
