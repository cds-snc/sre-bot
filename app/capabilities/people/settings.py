"""People settings: the [people] table of the configuration files."""

from datetime import date
from enum import StrEnum
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from pydantic_settings import SettingsConfigDict

from capabilities.people.domain import EMAIL_KEY_SECRET_MIN_LENGTH, IdentityProvider, Platform
from contracts.configuration import ConfigurationSlice, env_only

TERRAFORM_PLACEHOLDER = "set-outside-terraform"
"""The value terraform/ssm.tf gives a parameter until SRE sets the real one: no value."""


class ImportMode(StrEnum):
    """What an import job or the caller link does: nothing, compute and report only, or write."""

    OFF = "off"
    DRY_RUN = "dry_run"
    APPLY = "apply"


class SsoEmailSourceEntry(BaseModel):
    """One [[people.sso_email_sources]] entry: a platform workspace whose sign-in an IdP enforces, for the listed email domains."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    platform: Platform = Field(description="Platform of the workspace, such as slack.")
    tenant: str = Field(min_length=1, description="The workspace's tenant id: the Enterprise id, or the team id outside one.")
    idp: IdentityProvider = Field(description="The identity provider whose sign-in the workspace enforces.")
    allowed_domains: tuple[str, ...] = Field(
        min_length=1, description="Email domains whose addresses the rule may link; others are never linked."
    )
    confirmed_on: date = Field(
        description="Day an administrator last confirmed the workspace enforces sign-in through the IdP; it lapses after sso_email_reconfirm_days."
    )

    @field_validator("allowed_domains")
    @classmethod
    def _bare_domains(cls, domains: tuple[str, ...]) -> tuple[str, ...]:
        if any(not domain.strip() or "@" in domain for domain in domains):
            raise ValueError("an allowed domain is a bare domain such as example.org, not an address")
        return tuple(domain.strip().lower() for domain in domains)


class PeopleSettings(ConfigurationSlice):
    """Keys of [people]: the table, merge-hop bound, the Google and Slack imports and the SSO email link sources."""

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

    google_import_mode: ImportMode = Field(
        default=ImportMode.OFF,
        description="The Google Directory import: off registers no job, dry_run reports the counts it would write, apply writes.",
    )
    google_import_interval_minutes: int = Field(
        default=60, ge=15, description="Minutes between two runs of the Google Directory import."
    )
    google_import_lease_ttl_seconds: int = Field(
        default=900, ge=60, description="Lease time-to-live of the Google import across replicas, in seconds."
    )
    google_import_max_deactivations: int = Field(
        default=25,
        ge=0,
        description="Most people one Google import run turns inactive; above it the run turns none inactive and warns.",
    )
    google_import_max_identities: int = Field(
        default=20000,
        ge=1,
        description="Most Google identities the import expects to hold; more fails the run instead of reading a partial list.",
    )
    google_non_human_groups: tuple[str, ...] = env_only(
        "Directory group ids whose user members, direct or nested, are not people, such as shared mailboxes and service accounts.",
        "local",
        default=(),
    )

    slack_import_mode: ImportMode = Field(
        default=ImportMode.OFF,
        description="The Slack account import: off registers no job, dry_run reports the counts it would write, apply writes.",
    )
    slack_import_interval_minutes: int = Field(
        default=60, ge=15, description="Minutes between two runs of the Slack account import."
    )
    slack_import_lease_ttl_seconds: int = Field(
        default=900, ge=60, description="Lease time-to-live of the Slack import across replicas, in seconds."
    )
    slack_import_max_deactivations: int = Field(
        default=25,
        ge=0,
        description="Most accounts one Slack import run turns inactive; above it the run turns none inactive and warns.",
    )
    slack_import_max_accounts: int = Field(
        default=20000,
        ge=1,
        description="Most Slack accounts the import expects to hold; more fails the run instead of reading a partial list.",
    )
    sso_email_sources: tuple[SsoEmailSourceEntry, ...] = Field(
        default=(),
        description="Workspaces whose accounts the SSO email rule may link to people, one entry per platform tenant.",
    )
    sso_email_reconfirm_days: int = Field(
        default=365,
        ge=1,
        description="Days a source's confirmation stays valid; once lapsed the rule makes no new link from it.",
    )
    email_key_secret: SecretStr | None = env_only(
        "Secret of the email key, a keyed hash of each identity's email; unset, no email is keyed or matched.",
        "local",
        default=None,
    )
    backstage_link_mode: ImportMode = Field(
        default=ImportMode.OFF,
        description="Backstage callers: off resolves none, dry_run reads links and logs the verdicts, apply also links first-seen accounts.",
    )
    caller_link_retry_seconds: int = Field(
        default=60,
        ge=1,
        description="Seconds before an account that matched no person is decided again on its next request.",
    )
    caller_link_retry_max_entries: int = Field(
        default=10000,
        ge=1,
        description="Most unmatched accounts the retry window keeps in memory; past it the oldest is dropped.",
    )

    @field_validator("email_key_secret")
    @classmethod
    def _real_secret(cls, secret: SecretStr | None) -> SecretStr | None:
        if secret is None or secret.get_secret_value() in {"", TERRAFORM_PLACEHOLDER}:
            return None
        if len(secret.get_secret_value()) < EMAIL_KEY_SECRET_MIN_LENGTH:
            raise ValueError(f"the email key secret needs at least {EMAIL_KEY_SECRET_MIN_LENGTH} characters")
        return secret

    @field_validator("sso_email_sources")
    @classmethod
    def _one_entry_per_tenant(cls, sources: tuple[SsoEmailSourceEntry, ...]) -> tuple[SsoEmailSourceEntry, ...]:
        keys = [(source.platform, source.tenant) for source in sources]
        if len(set(keys)) != len(keys):
            raise ValueError("a platform tenant is listed once")
        return sources

    @field_validator("google_non_human_groups")
    @classmethod
    def _group_ids(cls, groups: tuple[str, ...]) -> tuple[str, ...]:
        ids = tuple(group.strip() for group in groups)
        if any(not group or "@" in group or any(char.isspace() for char in group) for group in ids):
            raise ValueError("a non-human group is a Directory group id, not an address")
        return tuple(dict.fromkeys(ids))


@lru_cache(maxsize=1)
def get_people_settings() -> PeopleSettings:
    """Return the process-wide [people] slice."""
    return PeopleSettings()
