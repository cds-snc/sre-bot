"""Webhooks settings: the [webhooks] table of the configuration files.

Every limit the sender-kind content and its engines enforce is a setting with a
default (decisions/webhooks.md Content rules), and so is every ingest bound: body caps,
deadlines, leases, the inbox's retention and retry policy, and the SNS fetch bounds
(decisions/webhooks.md 3 Pipeline), so an organisation tunes them in a configuration file
instead of in code.
"""

from datetime import timedelta
from enum import StrEnum
from functools import lru_cache
from typing import Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import SettingsConfigDict

from capabilities.webhooks.domain.limits import WebhookLimits
from capabilities.webhooks.domain.sns_senders import SnsSenderMode, SnsSenderPolicy
from contracts.configuration import ConfigurationError, ConfigurationSlice, env_only, installed_configuration_files


class UpgradeMode(StrEnum):
    """What the webhook instance upgrade job does: nothing (not registered), report only, or write."""

    OFF = "off"
    DRY_RUN = "dry_run"
    APPLY = "apply"


class WebhooksSettings(ConfigurationSlice):
    """Keys of [webhooks]: the limits on sender-kind content and on what its engines produce."""

    model_config = SettingsConfigDict(toml_table_header=("webhooks",), env_prefix="WEBHOOKS__")

    max_kind_file_bytes: int = Field(default=16384, ge=1, description="Largest sender-kind file, in bytes.")
    max_kinds: int = Field(default=200, ge=1, description="Most sender kinds a deployment provides.")
    max_kinds_per_instance: int = Field(default=20, ge=1, description="Most sender kinds one instance lists.")
    max_conditions: int = Field(default=50, ge=1, description="Most conditions in one kind's match, across groups.")
    max_condition_depth: int = Field(default=2, ge=1, description="Deepest nesting of all and any groups.")
    max_extracted_fields: int = Field(default=30, ge=1, description="Most fields one kind extracts.")
    max_field_value_chars: int = Field(default=4096, ge=1, description="Longest extracted text value; longer is cut.")
    max_list_items: int = Field(default=50, ge=1, description="Most elements in an extracted list; more are dropped.")
    max_url_chars: int = Field(default=2048, ge=1, description="Longest link URL accepted from a payload.")
    max_template_chars: int = Field(default=2048, ge=1, description="Longest template text in a sender kind.")
    max_title_chars: int = Field(default=150, ge=1, description="Longest rendered title; longer is cut with an ellipsis.")
    max_loop_iterations: int = Field(default=100, ge=1, description="Most loop iterations in one render.")
    max_render_chars: int = Field(default=3000, ge=1, description="Longest output of one template render.")
    max_context_depth: int = Field(default=10, ge=1, description="Deepest template context nesting.")
    email_lookups_per_message: int = Field(
        default=10, ge=1, description="Most distinct email addresses resolved to mentions in one message."
    )
    post_attempt_timeout_seconds: int = Field(
        default=2,
        ge=1,
        description="Timeout of one platform call while posting (a post or a mention lookup); posts are retried by the inbox, never in process.",
    )

    instances_table_name: str = Field(
        default="webhooks", min_length=1, description="Records table holding the webhook instances."
    )
    inbox_table_name: str = Field(
        default="sre_bot_webhook_inbox", min_length=1, description="Records table holding one inbox item per delivery."
    )
    inbox_ttl_seconds: int = Field(
        default=604800, ge=3600, description="How long an inbox item is kept, and so how long a delivery id is deduplicated."
    )
    inline_processing_deadline_seconds: float = Field(
        default=5.0, gt=0, le=30, description="Time the request spends processing an item before it answers."
    )
    processing_lease_margin_seconds: int = Field(
        default=30, ge=1, description="Time past the processing deadline before another worker may take an item over."
    )
    unavailable_retry_after_seconds: int = Field(
        default=30, ge=1, description="Retry-After sent with a 503 when nothing could be persisted."
    )
    retry_base_seconds: int = Field(default=30, ge=1, description="First retry delay; it doubles per attempt, with full jitter.")
    retry_max_seconds: int = Field(default=3600, ge=1, description="Longest delay between two attempts.")
    retry_max_attempts: int = Field(default=8, ge=1, description="Attempts before an item is dead-lettered.")
    sweeper_interval_seconds: int = Field(default=60, ge=10, description="How often the sweeper looks for due items.")
    sweeper_lease_ttl_seconds: int = Field(default=300, ge=1, description="Longest sweeper run; the run's lease length.")
    sweeper_batch_size: int = Field(default=25, ge=1, description="Most due items one sweeper run takes.")
    aws_sns_max_body_bytes: int = Field(
        default=524288, ge=1, description="Largest aws_sns body: about twice SNS's 256 KiB message, for the escaped envelope."
    )
    legacy_slack_json_max_body_bytes: int = Field(default=262144, ge=1, description="Largest legacy_slack_json body.")
    aws_sns_content_types: tuple[str, ...] = Field(
        default=("text/plain", "application/json"),
        min_length=1,
        description="Media types an aws_sns delivery may declare; SNS sends text/plain.",
    )
    legacy_slack_json_content_types: tuple[str, ...] = Field(
        default=("application/json",), min_length=1, description="Media types a legacy_slack_json delivery may declare."
    )
    max_json_depth: int = Field(default=64, ge=1, description="Deepest nesting of objects and arrays a body may have.")
    max_envelope_bytes: int = Field(
        default=358400, ge=1, description="Largest decoded envelope an inbox item holds, under the store's item limit."
    )
    idempotency_key_max_chars: int = Field(
        default=255, ge=1, description="Longest Idempotency-Key header a legacy_slack_json delivery may send."
    )
    sns_max_message_age_seconds: int = Field(
        default=86400,
        ge=3600,
        description="Oldest SNS Timestamp accepted; at most the inbox TTL, so a replay never outlives its dedupe key.",
    )
    sns_fetch_timeout_seconds: float = Field(
        default=3.0, gt=0, description="Timeout of one SNS certificate fetch or subscription confirmation."
    )
    sns_connect_retries: int = Field(default=2, ge=0, description="Retries of an SNS connection that never opened.")
    sns_certificate_cache_ttl_seconds: int = Field(
        default=86400, ge=60, description="How long a fetched SNS certificate is kept."
    )
    sns_certificate_cache_size: int = Field(default=32, ge=1, description="Most SNS certificates kept at once.")
    sns_sender_accounts: tuple[str, ...] = Field(
        default=(),
        description="AWS accounts (12 digits) whose SNS topics may subscribe a webhook and send to it; none listed refuses every subscription.",
    )
    sns_sender_account_groups: tuple[str, ...] = env_only(
        "Account groups, by id, whose active accounts (every group beneath included) join sns_sender_accounts; none listed adds nothing.",
        "local",
        default=(),
    )
    sns_sender_excluded_account_groups: tuple[str, ...] = env_only(
        "Account groups, by id, left out with everything beneath them; excluded wins.", "local", default=()
    )
    sns_sender_groups_refresh_minutes: int = Field(
        default=15, ge=1, description="Minutes between two reads of the account groups, on each replica."
    )
    sns_sender_groups_max_age_minutes: int = Field(
        default=360,
        ge=1,
        description="How long the last good read of the account groups counts while later reads fail; then sns_sender_accounts alone.",
    )
    sns_sender_account_mode: SnsSenderMode = Field(
        default=SnsSenderMode.REPORT_ONLY,
        description="What a notification from an unlisted account gets: report_only (reported, delivered) or enforce (refused).",
    )
    sns_topic_arn_max_chars: int = Field(default=320, ge=1, description="Longest SNS topic ARN the sender check reads.")
    sns_unlisted_sender_memory: int = Field(
        default=1000,
        ge=1,
        le=100000,
        description="Unlisted (instance, account) pairs remembered per process; each is reported to operators once while remembered, and again after it is forgotten past this bound.",
    )
    max_instances: int = Field(
        default=500, ge=1, description="Most instances the admin listing reads; past it the listing fails whole."
    )
    admin_page_size_default: int = Field(default=50, ge=1, description="Instances on a listing page when none is asked.")
    admin_page_size_max: int = Field(default=200, ge=1, description="Most instances one listing page may ask for.")
    admin_deliveries_default: int = Field(default=50, ge=1, description="Deliveries listed when no limit is asked.")
    admin_deliveries_max: int = Field(default=200, ge=1, description="Most deliveries one listing may ask for.")
    admin_text_max_chars: int = Field(
        default=100, ge=1, description="Longest instance name and owner team identifier an update may write."
    )
    admin_write_attempts: int = Field(
        default=2,
        ge=1,
        le=5,
        description="Reads and plans an admin write that names no revision makes before answering a write conflict.",
    )
    # TODO(TASK-37.6.2): the upgrade_* keys are deleted with the instance upgrade job.
    upgrade_mode: UpgradeMode = Field(
        default=UpgradeMode.OFF, description="Webhook instance upgrade job mode: off (not registered), dry_run or apply."
    )
    upgrade_interval_minutes: int = Field(default=30, ge=1, description="Minutes between two runs of the upgrade job.")
    upgrade_lease_ttl_seconds: int = Field(
        default=900, ge=1, description="Seconds one upgrade run holds its lease; longer than the job's longest run."
    )
    upgrade_max_items: int = Field(default=1000, ge=1, description="Most records one upgrade run reads; past it the run fails.")
    # TODO(TASK-37.5): the observation_* keys are deleted with the legacy route's delivery observation.
    observation_max_in_flight: int = Field(
        default=4,
        ge=1,
        description="Most delivery observations running at once; with none free one is skipped, so they never take the request path's workers.",
    )
    observation_max_topic_arns: int = Field(
        default=10, ge=1, description="Most SNS topics recorded on one instance; a further topic is not recorded."
    )
    observation_max_topic_arn_chars: int = Field(default=320, ge=1, description="Longest SNS topic ARN recorded.")

    @field_validator("sns_sender_accounts")
    @classmethod
    def _accounts_well_formed(cls, accounts: tuple[str, ...]) -> tuple[str, ...]:
        for account in accounts:
            if len(account) != 12 or not account.isascii() or not account.isdigit():
                raise ValueError("each sns_sender_accounts entry must be a 12-digit AWS account id")
        if len(set(accounts)) != len(accounts):
            raise ValueError("sns_sender_accounts lists an account more than once")
        return accounts

    @field_validator("sns_sender_account_groups", "sns_sender_excluded_account_groups")
    @classmethod
    def _groups_well_formed(cls, groups: tuple[str, ...]) -> tuple[str, ...]:
        if any(not group or any(character.isspace() for character in group) for group in groups):
            raise ValueError("each account group must be an id without spaces")
        if len(set(groups)) != len(groups):
            raise ValueError("an account group is listed more than once")
        return groups

    @model_validator(mode="after")
    def _bounds_fit(self) -> Self:
        if self.sns_max_message_age_seconds > self.inbox_ttl_seconds:
            raise ValueError("sns_max_message_age_seconds must not exceed inbox_ttl_seconds")
        if set(self.sns_sender_account_groups) & set(self.sns_sender_excluded_account_groups):
            raise ValueError("an account group is in both sns_sender_account_groups and sns_sender_excluded_account_groups")
        if self.sns_sender_groups_max_age_minutes <= self.sns_sender_groups_refresh_minutes:
            raise ValueError("sns_sender_groups_max_age_minutes must exceed sns_sender_groups_refresh_minutes")
        if self.retry_base_seconds > self.retry_max_seconds:
            raise ValueError("retry_base_seconds must not exceed retry_max_seconds")
        if self.admin_page_size_default > self.admin_page_size_max:
            raise ValueError("admin_page_size_default must not exceed admin_page_size_max")
        if self.admin_deliveries_default > self.admin_deliveries_max:
            raise ValueError("admin_deliveries_default must not exceed admin_deliveries_max")
        return self

    @property
    def sns_sender_groups_max_age(self) -> timedelta:
        """How long a read of the account groups counts."""
        return timedelta(minutes=self.sns_sender_groups_max_age_minutes)

    def sns_sender_policy(self) -> SnsSenderPolicy:
        """Return the floor over the configured accounts alone; a caller reads ``SenderAccounts.current()`` instead."""
        return SnsSenderPolicy(
            accounts=frozenset(self.sns_sender_accounts),
            mode=self.sns_sender_account_mode,
            max_topic_arn_chars=self.sns_topic_arn_max_chars,
        )

    def limits(self) -> WebhookLimits:
        """Return the limits as the frozen value the engines take."""
        return WebhookLimits(
            max_kinds_per_instance=self.max_kinds_per_instance,
            max_conditions=self.max_conditions,
            max_condition_depth=self.max_condition_depth,
            max_extracted_fields=self.max_extracted_fields,
            max_field_value_chars=self.max_field_value_chars,
            max_list_items=self.max_list_items,
            max_url_chars=self.max_url_chars,
            max_template_chars=self.max_template_chars,
            max_title_chars=self.max_title_chars,
            max_loop_iterations=self.max_loop_iterations,
            max_render_chars=self.max_render_chars,
            max_context_depth=self.max_context_depth,
            email_lookups_per_message=self.email_lookups_per_message,
            max_json_depth=self.max_json_depth,
        )


@lru_cache(maxsize=1)
def get_webhooks_settings() -> WebhooksSettings:
    """Return the process-wide [webhooks] slice."""
    return WebhooksSettings()


def content_settings() -> WebhooksSettings:
    """Return the slice that checks sender-kind files: the loaded one, or its defaults outside the app.

    The app installs its configuration files before content loads, so boot checks files
    against the configured limits. The content validator (``bin.check_content_schemas``) runs
    over any root without an environment's configuration and checks against the defaults,
    as it does for the [content] ceilings (decisions/provisioned-content.md).
    """
    try:
        installed_configuration_files()
    except ConfigurationError:
        return WebhooksSettings.model_construct()
    return get_webhooks_settings()
