"""Audit settings: the [audit] table of the configuration files."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice


class AuditSettings(ConfigurationSlice):
    """Keys of [audit]: table_name, retention_days, reason_max_chars.

    Long-term retention belongs to the audit sink, not this table (decisions/observability.md
    Audit records); the table keeps recent records for operational reads.
    """

    model_config = SettingsConfigDict(toml_table_header=("audit",), env_prefix="AUDIT__")

    table_name: str = Field(default="sre_bot_audit_trail", min_length=1, description="Record table holding audit records.")
    retention_days: int = Field(default=90, ge=1, le=3650, description="Days a stored audit record is kept before it expires.")
    reason_max_chars: int = Field(
        default=500,
        ge=1,
        le=2000,
        description="Characters of a caller's reason kept on a record; longer ones end in an ellipsis.",
    )


@lru_cache(maxsize=1)
def get_audit_settings() -> AuditSettings:
    """Return the process-wide [audit] slice."""
    return AuditSettings()
