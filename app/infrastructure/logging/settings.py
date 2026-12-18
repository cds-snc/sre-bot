"""Structured logging settings owned by the logging infrastructure."""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice
from infrastructure.logging.paths import ROUTE_TEMPLATE


class LoggingSettings(ConfigurationSlice):
    """Root log level, extra redaction keys, credential-bearing routes and the user agent cap, read from [logging].

    Environment overrides: LOGGING__LOG_LEVEL, LOGGING__REDACTION_EXTRA_KEYS (JSON array
    of extra deny-list key substrings), LOGGING__REDACTED_ROUTE_TEMPLATES (JSON array of
    route templates whose last path segment is a credential, logged as the template on the
    access event), LOGGING__USER_AGENT_MAX_CHARS (the caller's user agent is cut to this
    many characters on the access event).
    """

    model_config = SettingsConfigDict(toml_table_header=("logging",), env_prefix="LOGGING__")

    log_level: str = "INFO"
    redaction_extra_keys: tuple[str, ...] = ()
    redacted_route_templates: tuple[str, ...] = ("/hook/{webhook_id}", "/api/v1/hook/{webhook_id}")
    user_agent_max_chars: int = Field(
        default=256,
        ge=32,
        le=2048,
        description="Characters of the caller's user agent kept on the access event; the header is caller-controlled text.",
    )

    @field_validator("redacted_route_templates")
    @classmethod
    def _templates_end_in_one_placeholder(cls, templates: tuple[str, ...]) -> tuple[str, ...]:
        """Each template is a path prefix ending in a slash, then one ``{name}`` placeholder as its last segment."""
        malformed = [index for index, template in enumerate(templates) if ROUTE_TEMPLATE.match(template) is None]
        if malformed:
            # Positions only: a configuration error never echoes a configured value (contracts/configuration.py).
            raise ValueError(f"redacted_route_templates entries at positions {malformed} need a '/prefix/{{name}}' form")
        return templates


@lru_cache(maxsize=1)
def get_logging_settings() -> LoggingSettings:
    """Singleton provider for logging settings."""
    return LoggingSettings()
