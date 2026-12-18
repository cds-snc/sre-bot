"""Incident core settings: the [incident_core] table of the configuration files.

The record tables, the cap on a whole-table read of the incidents table, the
severities offered for a new choice, the time zone, the rule for AI on security incidents, the
new-incident system policy, and the incident Google document ids every subdomain shares. Vendor tenant ids stay in the vendor slices and reach the
incident feature through the configured-systems read. The document ids are non-public
values (decisions/configuration.md): declared empty in base.toml, set only from the
environment as INCIDENT_CORE__<FIELD>. An empty id does not fail boot; the legacy code
fails at first use, and each rebuilt subdomain states the ids it needs when it registers.
"""

from enum import StrEnum
from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BeforeValidator, Field, field_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice, env_only
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import Severity


def _whole_number(value: object) -> object:
    """Refuse what pydantic would coerce to a level: a boolean, a string or a float."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("a severity level is a whole number")
    return value


class SecurityIncidentAI(StrEnum):
    """Whether a security incident's content may reach a model: on the responder's confirmation, or never."""

    CONFIRM = "confirm"
    OFF = "off"


class IncidentCoreSettings(ConfigurationSlice):
    """Table names of the incident record, the system that hosts new incidents, and the shared document ids.

    Keys of [incident_core]:
        incidents_table, timeline_table, status_updates_table, bindings_table, members_table, full_read_max_items,
        timeline_update_attempts, conversation_name_attempts, dev_conversation_names,
        offered_severities, time_zone, security_incident_ai, new_incident_system (absent: unset).

    Environment only (non-public values):
        INCIDENT_CORE__FOLDER_ID, INCIDENT_CORE__REPORT_TEMPLATE_ID, INCIDENT_CORE__LIST_SHEET_ID.
    """

    model_config = SettingsConfigDict(toml_table_header=("incident_core",), env_prefix="INCIDENT_CORE__")

    # Defaults are the tables terraform/dynamodb.tf provisions.
    incidents_table: str = Field(default="incidents", description="Records table holding one item per incident.")
    timeline_table: str = Field(
        default="sre_bot_incident_timeline",
        description="Records table holding the timeline entries of every incident.",
    )
    status_updates_table: str = Field(
        default="sre_bot_incident_status_updates",
        description="Records table holding every incident's public status updates, each its own item.",
    )
    bindings_table: str = Field(
        default="sre_bot_incident_bindings",
        description="Records table holding the places each incident is bound to, one item per binding.",
    )
    members_table: str = Field(
        default="sre_bot_incident_members",
        description="Records table holding the members added by hand to each incident, one item per member.",
    )
    full_read_max_items: int = Field(
        default=10000,
        ge=1,
        description="Most items a whole-table read of the incidents table returns; past it the read fails instead of truncating.",
    )
    timeline_update_attempts: int = Field(
        default=3,
        ge=1,
        description=(
            "Most revision-guarded writes one report timeline update makes, each from a fresh read; "
            "a lost guard or an unconfirmed write is recomputed, never slept on."
        ),
    )
    conversation_name_attempts: int = Field(
        default=5,
        ge=1,
        description=(
            "Most names an incident's conversation is tried under: the first, then a -<attempt> suffix "
            "from the second; the next name is tried only when the current one is proven another's."
        ),
    )
    dev_conversation_names: bool = Field(
        default=False,
        description=(
            "Whether incident conversation names start incident-dev- instead of incident-, "
            "so a non-production instance's conversations are told apart from production's."
        ),
    )
    offered_severities: tuple[Annotated[Severity, BeforeValidator(_whole_number)], ...] = Field(
        default=tuple(Severity),
        description=(
            "Severity levels offered for a new choice, in display order: a non-empty subset of Severity. "
            "Unset is always offered, and a stored level outside the list stays valid."
        ),
    )
    time_zone: str = Field(
        default="America/Toronto",
        description="IANA time zone incident times are rendered in, where the reader's own zone is not used.",
    )
    security_incident_ai: SecurityIncidentAI = Field(
        default=SecurityIncidentAI.CONFIRM,
        description=(
            "Whether the content of a security incident, or of one whose flag cannot be read, may reach a model: "
            "confirm (each request, on the responder's confirmation) or off (never)."
        ),
    )
    new_incident_system: WorkplaceSystem | None = Field(
        default=None,
        description=(
            "Workplace system that creates a new incident's report and video call. "
            "Unset means the only configured system (decisions/incident-management.md)."
        ),
    )
    folder_id: str = env_only("Google Drive folder holding every incident's folder.", "codespaces", default="")
    report_template_id: str = env_only("Google Docs template a new incident report is copied from.", "codespaces", default="")
    list_sheet_id: str = env_only("Google Sheets spreadsheet listing every incident.", "codespaces", default="")

    @field_validator("incidents_table", "timeline_table", "status_updates_table", "bindings_table")
    @classmethod
    def _require_table_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a table name must not be blank")
        return value

    @field_validator("time_zone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:  # OSError: a directory of zones, such as America.
            raise ValueError(f"{value!r} is not an IANA time zone") from exc
        return value

    @field_validator("offered_severities")
    @classmethod
    def _offered_once_each(cls, offered: tuple[Severity, ...]) -> tuple[Severity, ...]:
        if not offered:
            raise ValueError("needs at least one level")
        if len(set(offered)) != len(offered):
            raise ValueError("lists a level more than once")
        return offered


@lru_cache(maxsize=1)
def get_incident_core_settings() -> IncidentCoreSettings:
    """Return the process-wide [incident_core] slice."""
    return IncidentCoreSettings()
