"""Incident response settings: the [incident_response] table of the configuration files.

The declare path's Slack ids are deployment configuration, committed in the environment
file. The handbook id is a non-public value (decisions/configuration.md): declared empty in
base.toml, set only from the environment as INCIDENT_RESPONSE__HANDBOOK_ID; so is the Notify
placement folder id (INCIDENT_RESPONSE__NOTIFY_MANAGEMENT_PLACEMENT_ID). A declared incident's
initial status and the roles that may turn its security flag off are organisation policy, so they
are keys here, never code constants. The legacy declare path in modules/incident reads this
slice until it is deleted. The upgrade_* keys drive the incident legacy upgrade job the plugin
registers; TASK-145.13 deletes them with it. The list_rebuild_* keys drive the daily incident list rebuild, the list projection's
standing reconcile (decisions/workplace-systems.md, rule 5).
"""

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice, env_only
from features.incident.common.vocabulary import IncidentRole, IncidentStatus


class UpgradeMode(StrEnum):
    """What the incident legacy upgrade job does: nothing (not registered), report only, or write."""

    OFF = "off"
    DRY_RUN = "dry_run"
    APPLY = "apply"


class ListRebuildMode(StrEnum):
    """What the incident list rebuild job does: nothing (not registered), report only, or write the sheet."""

    OFF = "off"
    DRY_RUN = "dry_run"
    APPLY = "apply"


class SecurityIncidentConversation(StrEnum):
    """Who can find and read the conversation created for an incident declared as a security incident."""

    PUBLIC = "public"
    PRIVATE = "private"


class IncidentResponseSettings(ConfigurationSlice):
    """Where a new incident is announced, which groups it invites, and the documents it links to.

    Keys of [incident_response]:
        announcement_channel_id: channel new incidents are announced in; empty for none.
        security_group_id: user group invited to a security incident; empty for none.
        admin_group_id: user group of the bot's administrators, invited to a security incident too; empty for none.
        policy_group_id: user group (@incident-policy) invited when policy help is requested; empty for none.
        notify_management_group_id: user group invited to a Notify product incident; empty for none.
        initial_status: the status a declared incident starts in, Open or In Progress; default Open.
        security_flag_change_roles: incident roles whose holders may turn the security flag off; default the
            incident commander. The declarer may when nobody holds any of them.
        security_incident_conversation: whether an incident declared as a security incident gets a public or a
            private conversation; default public.
        members_enabled: whether incident membership grants access and members can be added; a release toggle,
            off by default, deleted at cutover.
        member_change_roles: incident roles whose holders may add and remove members; default the incident
            commander. The declarer may when nobody holds any of them.
        members_max_added: most members one incident may have added by hand.
        stale_nudge_schedule: UTC time (HH:MM) the stale nudge runs at each day.
        stale_after_days: days without a person's post that make an open incident stale.
        stale_nudge_lease_ttl_seconds: lease one nudge run holds, sized to the job's longest run.
        summary_history_limit: messages a summary reads when no limit is asked for.
        summary_max_history_limit: most messages a summary reads, whatever is asked for.
        summary_default_since_hours: hours it reads back when the conversation's start is unknown.
        summary_max_output_tokens: completion budget of one summary.
        upgrade_mode: the incident legacy upgrade job's mode; off registers nothing.
        upgrade_interval_minutes: minutes between two runs of the upgrade job.
        upgrade_lease_ttl_seconds: lease one run holds, sized to the job's longest run.
        list_rebuild_mode: the incident list rebuild job's mode; off registers nothing.
        list_rebuild_schedule: UTC time (HH:MM) the list rebuild runs at each day.
        list_rebuild_lease_ttl_seconds: lease one rebuild run holds, sized to the job's longest run.
        api_page_size_default: incidents on a page of the incident API's listing when none is asked for.
        api_page_size_max: most incidents one page may ask for.
        card_lookup_messages: newest messages read when looking for the bot's own card after an uncertain post.
        card_refresh_attempts: most renders of each card one refresh makes, each from a fresh read of the record.

    Environment only (non-public values):
        INCIDENT_RESPONSE__HANDBOOK_ID.
        INCIDENT_RESPONSE__NOTIFY_MANAGEMENT_PLACEMENT_ID: the report placement (Drive folder) whose
            incidents invite the Notify management group; empty for none. TODO(TASK-165.1): the
            product catalogue replaces this placement trigger.
    """

    model_config = SettingsConfigDict(toml_table_header=("incident_response",), env_prefix="INCIDENT_RESPONSE__")

    announcement_channel_id: str = Field(default="", description="Slack channel id new incidents are announced in.")
    security_group_id: str = Field(default="", description="Slack user group id invited to a security incident.")
    admin_group_id: str = Field(
        default="", description="Slack user group id of the bot's administrators, invited to a security incident too."
    )
    policy_group_id: str = Field(
        default="", description="Slack user group id (@incident-policy) invited when policy help is requested."
    )
    notify_management_group_id: str = Field(default="", description="Slack user group id invited to a Notify product incident.")
    initial_status: IncidentStatus = Field(
        default=IncidentStatus.OPEN, description="Status a declared incident starts in: Open or In Progress."
    )
    security_flag_change_roles: tuple[IncidentRole, ...] = Field(
        default=(IncidentRole.INCIDENT_COMMANDER,),
        description=(
            "Incident roles whose holders may turn an incident's security flag off; the declarer may when none of them is held."
        ),
    )
    members_enabled: bool = Field(
        default=False,
        description=(
            "Whether incident membership grants access to a security incident and members can be added in Slack; "
            "a release toggle, deleted once members are on in production."
        ),
    )
    member_change_roles: tuple[IncidentRole, ...] = Field(
        default=(IncidentRole.INCIDENT_COMMANDER,),
        description="Incident roles whose holders may add and remove members; the declarer may when none of them is held.",
    )
    members_max_added: int = Field(
        default=50,
        ge=1,
        le=100,
        description="Most members one incident may have added by hand; the Slack picker allows no more.",
    )
    security_incident_conversation: SecurityIncidentConversation = Field(
        default=SecurityIncidentConversation.PUBLIC,
        description="Conversation an incident declared as a security incident gets: public or private.",
    )
    stale_nudge_schedule: str = Field(
        default="16:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="UTC time (HH:MM) the stale nudge runs at each day."
    )
    stale_after_days: int = Field(default=14, ge=1, description="Days without a person's post that make an open incident stale.")
    stale_nudge_lease_ttl_seconds: int = Field(
        default=1800, ge=1, description="Seconds one stale nudge run holds its lease; longer than the job's longest run."
    )
    upgrade_mode: UpgradeMode = Field(
        default=UpgradeMode.OFF, description="Incident legacy upgrade job mode: off (not registered), dry_run or apply."
    )
    upgrade_interval_minutes: int = Field(default=30, ge=1, description="Minutes between two runs of the upgrade job.")
    upgrade_lease_ttl_seconds: int = Field(
        default=900, ge=1, description="Seconds one upgrade run holds its lease; longer than the job's longest run."
    )
    list_rebuild_mode: ListRebuildMode = Field(
        default=ListRebuildMode.OFF, description="Incident list rebuild job mode: off (not registered), dry_run or apply."
    )
    list_rebuild_schedule: str = Field(
        default="07:00",
        pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
        description="UTC time (HH:MM) the incident list rebuild runs at each day.",
    )
    list_rebuild_lease_ttl_seconds: int = Field(
        default=600, ge=1, description="Seconds one list rebuild run holds its lease; longer than the job's longest run."
    )
    summary_history_limit: int = Field(default=750, ge=1, description="Messages a summary reads when no limit is asked for.")
    summary_max_history_limit: int = Field(
        default=1000, ge=1, description="Most messages a summary reads, whatever is asked for."
    )
    summary_default_since_hours: int = Field(
        default=24, ge=1, description="Hours a summary reads back when the conversation's start is unknown."
    )
    summary_max_output_tokens: int = Field(default=3000, ge=1, description="Completion budget of one summary.")
    api_page_size_default: int = Field(default=50, ge=1, description="Incidents on an API listing page when none is asked.")
    api_page_size_max: int = Field(default=200, ge=1, description="Most incidents one API listing page may ask for.")
    card_lookup_messages: int = Field(
        default=50,
        ge=1,
        description="Newest conversation messages read when looking for the bot's own card after an uncertain post.",
    )
    card_refresh_attempts: int = Field(
        default=3,
        ge=1,
        description=(
            "Most renders of each incident card one refresh makes, each from a fresh read of the record; "
            "a refresh out of attempts is logged and the next change renders the card again."
        ),
    )
    handbook_id: str = env_only("Google Docs id of the incident management handbook.", "codespaces", default="")
    notify_management_placement_id: str = env_only(
        "Drive folder id of the report placement whose incidents invite the Notify management group.",
        "codespaces",
        default="",
    )

    @field_validator("initial_status")
    @classmethod
    def _declarable(cls, value: IncidentStatus) -> IncidentStatus:
        if not value.is_declarable:
            raise ValueError(f"a declared incident starts Open or In Progress, not {value.value}")
        return value

    @field_validator("security_flag_change_roles", "member_change_roles")
    @classmethod
    def _roles_once_each(cls, value: tuple[IncidentRole, ...]) -> tuple[IncidentRole, ...]:
        if not value:
            raise ValueError("needs at least one incident role")
        if len(set(value)) != len(value):
            raise ValueError("lists a role more than once")
        return value

    @model_validator(mode="after")
    def _default_page_fits(self) -> IncidentResponseSettings:
        if self.api_page_size_default > self.api_page_size_max:
            raise ValueError("api_page_size_default must not exceed api_page_size_max")
        return self


@lru_cache(maxsize=1)
def get_incident_response_settings() -> IncidentResponseSettings:
    """Return the process-wide [incident_response] slice."""
    return IncidentResponseSettings()
