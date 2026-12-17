"""The configuration phase result: validated slices and the HostInfo built from them."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import structlog
from pydantic import ValidationError

from capabilities.ai_writing.settings import get_ai_writing_settings
from capabilities.audit.settings import get_audit_settings
from capabilities.cloud_accounts.settings import get_cloud_accounts_settings
from capabilities.directory.settings import DirectorySettings, get_directory_settings
from capabilities.managed_content.settings import get_managed_content_settings
from capabilities.oncall.settings import get_oncall_settings
from contracts.configuration import (
    ConfigurationError,
    HostInfo,
    built_slices,
    describe_validation_error,
    install_configuration_files,
    install_host_info,
)
from contracts.slack.transport import SlackTransportInfo, install_slack_transport_info
from features.cloud_operations.spending.settings import get_cloud_operations_spending_settings
from features.incident.common.settings import get_incident_core_settings
from features.incident.postmortem.settings import get_incident_postmortem_settings
from features.incident.response.settings import get_incident_response_settings
from features.notify_key_leak.settings import get_notify_api_key_leak_settings
from features.talent.settings import get_talent_settings
from infrastructure.configuration.features.aws_ops import get_aws_feature_settings
from infrastructure.configuration.features.sre_ops import SreOpsSettings, get_sre_ops_settings
from infrastructure.content.settings import get_content_settings
from infrastructure.coordination.settings import get_conditional_write_settings
from infrastructure.logging.settings import get_logging_settings
from infrastructure.logging.setup import (
    configure_bootstrap_logging,
    configure_logging,
    install_uncaught_exception_hook,
)
from infrastructure.queue.settings import QueueSettings, get_queue_settings
from infrastructure.rate_limit.settings import check_store_allowed_in, get_rate_limit_store_settings
from infrastructure.security.settings import SecuritySettings, get_security_settings
from integrations.aws.settings import get_aws_settings
from integrations.canada_holidays.settings import get_canada_holidays_settings
from integrations.github.settings import get_github_settings
from integrations.google_workspace.settings import GoogleWorkspaceSettings, get_google_workspace_settings
from integrations.maxmind.settings import get_maxmind_settings
from integrations.notify.settings import get_notify_settings
from integrations.openai.settings import get_openai_settings
from integrations.opsgenie.settings import get_opsgenie_settings
from integrations.sentinel.settings import get_sentinel_settings
from integrations.slack.settings import SlackSettings, get_slack_settings
from integrations.trello.settings import get_trello_settings
from jobs.settings import SchedulerSettings, get_scheduler_settings
from modules.atip.settings import get_atip_settings
from server.configuration.identity import IdentitySettings, build_service_identity, get_identity_settings
from server.configuration.loader import TomlConfigurationFiles, load_configuration_files
from server.configuration.server_settings import ServerSettings, get_server_settings
from server.configuration.summary import summarize
from server.languages.settings import get_language_settings
from server.plugins.manager import installed_plugin_names
from server.plugins.settings import check_plugin_enablement, get_plugins_settings
from server.security.settings import get_authorization_settings, get_rate_limit_settings
from server.slack.settings import SlackTransportSettings, get_slack_transport_settings


class SlackKey(StrEnum):
    """The Slack slice keys the transport rules name."""

    TENANT = "[slack.tenant] team_id or enterprise_id"
    BOT = "SLACK__BOT_TOKEN"
    APP = "SLACK__APP_TOKEN"
    SIGNING = "SLACK__SIGNING_SECRET"


@dataclass(frozen=True)
class HostConfiguration:
    """Everything the lifespan reads from the configuration phase."""

    host_info: HostInfo
    server: ServerSettings
    security: SecuritySettings
    directory: DirectorySettings
    sre_ops: SreOpsSettings
    slack_transport: SlackTransportSettings
    scheduler: SchedulerSettings
    queue: QueueSettings
    disabled_plugins: frozenset[str]


def build_host_info(identity: IdentitySettings, server: ServerSettings) -> HostInfo:
    """Combine the deployment identity and the [server] slice into the host facts."""
    return HostInfo(
        environment=identity.environment,
        git_sha=identity.git_sha,
        public_base_url=server.public_base_url,
    )


def refuse_dev_bypass_in_production(host: HostInfo, security: SecuritySettings) -> None:
    """Fail boot when production would carry the dev bypass flag or token (decisions/security.md).

    The per-request guards already refuse the bypass in production; a flag or token
    present there is a deploy-coupled defect, so it stops the deploy instead.
    """
    if host.environment != "production":
        return
    if security.dev_bypass_enabled:
        raise ConfigurationError("[security] dev_bypass_enabled is true in production; the dev bypass is local only")
    if security.dev_bypass_token is not None:
        raise ConfigurationError("SECURITY__DEV_BYPASS_TOKEN is set in production; the dev bypass is local only")


def warn_on_weakened_security(host: HostInfo, security: SecuritySettings) -> None:
    """Log a WARNING for each security-weakening setting at boot, naming the setting and never a value.

    The dev bypass flag is warned about outside production only, since production refuses
    to boot with it (refuse_dev_bypass_in_production). An empty issuer list leaves every
    authenticated endpoint failing at runtime, so it warns in every environment.
    """
    log = structlog.get_logger(__name__)
    if host.environment != "production" and security.dev_bypass_enabled:
        log.warning("security_setting_weakened", phase="configuration", setting="security.dev_bypass_enabled")
    if not security.issuers:
        log.warning("security_setting_weakened", phase="configuration", setting="security.issuers")


def validate_queue_scheduler(queue: QueueSettings, scheduler: SchedulerSettings) -> None:
    """Fail boot when the queue is on and the scheduler is off (decisions/lifecycle.md).

    The outbox relay that sends committed outbox entries is a scheduler job, so the queue
    without the scheduler would leave every entry pending.
    """
    if queue.enabled and not scheduler.enabled:
        raise ConfigurationError(
            "[queue] enabled is true but [scheduler] enabled is false; the outbox relay runs on the scheduler"
        )


def validate_slack_transport(transport: SlackTransportSettings, slack: SlackSettings) -> None:
    """Fail boot when the transport switched on lacks what its delivery mode needs (decisions/transport-slack.md).

    The rules join the [slack_transport] slice with the Slack vendor slice, so they run here
    rather than in either slice. Messages name the key, never a value. Socket Mode without
    the signing secret is production's shape: it boots, with a debug notice; the configuration summary shows the secret set or unset.
    """
    if not transport.enabled:
        return
    if slack.tenant is None:
        raise ConfigurationError(f"{SlackKey.TENANT} is required when [slack_transport] enabled is true")
    if not slack.bot_token:
        raise ConfigurationError(f"{SlackKey.BOT} is required when [slack_transport] enabled is true")
    if transport.socket_mode and not slack.app_token:
        raise ConfigurationError(f"{SlackKey.APP} is required when [slack_transport] socket_mode is true")
    if not transport.socket_mode and not slack.signing_secret:
        raise ConfigurationError(f"{SlackKey.SIGNING} is required when [slack_transport] socket_mode is false")
    if transport.socket_mode and not slack.signing_secret:
        structlog.get_logger(__name__).debug(
            "slack_signing_secret_not_set_in_socket_mode",
            detail=(
                f"{SlackKey.SIGNING} is not set. Socket Mode does not need it for request authenticity "
                "(the connection handshake carries that), but it must be configured before switching to "
                "HTTP Events mode ([slack_transport] socket_mode = false), which fails boot without it."
            ),
        )


# The legacy incident handlers in modules/ use Google Workspace (documents, Drive, calendar) and are
# not plugins, so they cannot state the requirement through register_requirements (decisions/plugins.md).
# The host states it while they are registered; TASK-145.13 deletes app/modules/incident and this rule.
# No ENVIRONMENT comparison: every environment that switches the transport on needs the tenant.
LEGACY_INCIDENT_GOOGLE_KEY = "GOOGLE_WORKSPACE__TENANT__CUSTOMER_ID"


def validate_legacy_incident_google_tenant(transport: SlackTransportSettings, google: GoogleWorkspaceSettings) -> None:
    """Fail boot when the transport is switched on without a Google Workspace tenant (decisions/configuration.md).

    A half tenant entry already fails inside the Google slice, so a tenant present here is complete.
    The message names the key, never a value.
    """
    if transport.enabled and google.tenant is None:
        raise ConfigurationError(f"{LEGACY_INCIDENT_GOOGLE_KEY} is required when [slack_transport] enabled is true")


def load_host_configuration(directory: Path | None = None) -> HostConfiguration:
    """Run the configuration phase once: select, check and install the files, validate every host slice.

    A bootstrap pipeline renders a failure before the [logging] slice loads as one JSON line.
    Logging is then configured right after the identity and [logging] slices, so every later
    configuration event, a failure included, renders through the one pipeline
    (decisions/observability.md). Any invalid environment, file, table or key raises
    here, before the app is built.
    """
    configure_bootstrap_logging()
    install_uncaught_exception_hook(reported=(ConfigurationError, ValidationError))
    try:
        identity = get_identity_settings()
        files = load_configuration_files(identity.environment, directory)
        install_configuration_files(files)
        logging_settings = get_logging_settings()
    except ValidationError as error:
        # Logged once here and re-raised unchanged; the uncaught-exception hook skips both types.
        _log_invalid(ConfigurationError(describe_validation_error(error)))
        raise
    except ConfigurationError as error:
        _log_invalid(error)
        raise
    configure_logging(identity.environment, logging_settings, static_fields=build_service_identity(identity).log_fields())
    try:
        configuration = _validate_slices(identity)
    except ValidationError as error:
        # A slice not yet on the files raises pydantic's error, whose message renders every input value.
        failure = ConfigurationError(describe_validation_error(error))
        _log_invalid(failure)
        raise failure from None
    except ConfigurationError as error:
        _log_invalid(error)
        raise
    _log_configuration_summary(files)
    return configuration


def _log_invalid(error: ConfigurationError) -> None:
    structlog.get_logger(__name__).critical("configuration_invalid", phase="configuration", error=str(error))


def _log_configuration_summary(files: TomlConfigurationFiles) -> None:
    """Log one configuration_slice event per slice the phase built, then the configuration_summary that closes the phase."""
    summary = summarize(built_slices())
    log = structlog.get_logger(__name__)
    events = summary.slice_events()
    for event in events:
        log.info("configuration_slice", phase="configuration", **event)
    log.info(
        "configuration_summary",
        phase="configuration",
        files=[path.name for path in files.paths],
        config_hash=summary.config_hash,
        slices=[event["slice"] for event in events],
    )


def _validate_slices(identity: IdentitySettings) -> HostConfiguration:
    server = get_server_settings()
    security = get_security_settings()
    directory_settings = get_directory_settings()
    get_audit_settings()
    get_conditional_write_settings()
    rate_limit_store = get_rate_limit_store_settings()
    get_content_settings()
    sre_ops = get_sre_ops_settings()
    get_language_settings()
    get_authorization_settings()
    get_rate_limit_settings()
    # Vendor and feature slices validate with the host slices: an invalid entry fails boot here.
    slack_transport = get_slack_transport_settings()
    validate_slack_transport(slack_transport, get_slack_settings())
    scheduler = get_scheduler_settings()
    queue = get_queue_settings()
    validate_queue_scheduler(queue, scheduler)
    get_aws_settings()
    validate_legacy_incident_google_tenant(slack_transport, get_google_workspace_settings())
    get_openai_settings()
    get_ai_writing_settings()
    get_cloud_accounts_settings()
    get_managed_content_settings()
    get_oncall_settings()
    get_notify_settings()
    get_trello_settings()
    get_opsgenie_settings()
    get_github_settings()
    get_maxmind_settings()
    get_canada_holidays_settings()
    get_sentinel_settings()
    get_notify_api_key_leak_settings()
    get_atip_settings()
    get_aws_feature_settings()
    # The feature slices the legacy modules read; a rebuilt subdomain states its required ids when it registers.
    get_incident_core_settings()
    get_incident_response_settings()
    get_incident_postmortem_settings()
    get_cloud_operations_spending_settings()
    get_talent_settings()
    plugins = get_plugins_settings()
    check_plugin_enablement(plugins, installed_plugin_names())
    host = build_host_info(identity, server)
    refuse_dev_bypass_in_production(host, security)
    warn_on_weakened_security(host, security)
    check_store_allowed_in(rate_limit_store, host.environment)
    install_host_info(host)
    install_slack_transport_info(SlackTransportInfo(command_prefix=slack_transport.command_prefix))
    return HostConfiguration(
        host_info=host,
        server=server,
        security=security,
        directory=directory_settings,
        sre_ops=sre_ops,
        slack_transport=slack_transport,
        scheduler=scheduler,
        queue=queue,
        disabled_plugins=plugins.disabled(),
    )
