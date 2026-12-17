import threading
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import cast

import structlog
import svcs
from fastapi import FastAPI
from slack_bolt import App
from structlog.stdlib import BoundLogger

from capabilities.directory.api import get_directory_provider
from capabilities.directory.settings import DirectorySettings
from contracts.configuration import HostInfo
from contracts.content import ContentCatalogue, ContentLoadError
from contracts.coordination import IdempotencyStore
from contracts.i18n.resources import I18nResourceSpec
from contracts.plugins.enablement import EnabledPlugins
from contracts.queue import QueueService
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.services import ServiceScopeOpener
from contracts.slack.registrar import SlackCommandRegistrar
from infrastructure.content.loader import ContentLoader
from infrastructure.content.settings import ContentSettings, get_content_settings
from infrastructure.coordination import build_idempotency_store
from infrastructure.i18n import (
    I18nResourceRegistry,
    TranslationService,
    get_translation_service,
)
from infrastructure.queue.consumer import ConsumerHost
from infrastructure.queue.settings import QueueSettings
from infrastructure.security import get_jwks_manager
from infrastructure.security.settings import SecuritySettings
from integrations.slack.provider import get_slack_provider
from integrations.slack.settings import get_slack_settings
from jobs import scheduled_tasks
from jobs.settings import SchedulerSettings
from modules import (
    atip,
    aws,
    dev,
    incident_helper,
    role,
    secret,
    sre,
    webhook_helper,
)
from server.configuration import HostConfiguration
from server.configuration.loader import CONFIG_DIR
from server.configuration.summary import summarize
from server.configured_systems import read_configured_systems
from server.i18n.translator import register_translator
from server.plugins.boot import call_hook_per_plugin, plugin_built_slices, reset_plugin_built_slices
from server.plugins.extension_points import run_extension_points
from server.plugins.manager import (
    FeaturePluginManager,
    get_plugin_manager,
    load_plugins,
    register_background_jobs,
    register_feature_integrations,
    resolve_plugin_requirements,
)
from server.plugins.permissions import collect_permissions
from server.plugins.queue_handlers import collect_queue_handlers
from server.queue_host import register_queue_jobs, start_queue_host
from server.security.permissions import initialize_authorization
from server.services import SvcsServiceScopeOpener, initialize_core_services
from server.slack.tenant_guard import install_slack_tenant_guard


def _get_logger_from_app() -> BoundLogger:
    # The configuration phase in the app factory already configured logging.
    return structlog.stdlib.get_logger()


def _log_plugin_configuration_summary(logger: BoundLogger) -> None:
    """Log one configuration_slice event per slice each plugin's boot first built, then the summary naming them.

    A disabled plugin never builds its slices, so it has no entry.
    """
    plugins: list[dict[str, object]] = []
    for plugin, built in plugin_built_slices().items():
        summary = summarize(built)
        events = summary.slice_events()
        for event in events:
            logger.info("configuration_slice", phase="plugin_boot", plugin=plugin, **event)
        plugins.append({"plugin": plugin, "config_hash": summary.config_hash, "slices": [event["slice"] for event in events]})
    logger.info("plugin_configuration_summary", phase="plugin_boot", plugins=plugins)


def _register_legacy_handlers(bot: App, logger: BoundLogger, scopes: ServiceScopeOpener) -> None:
    logger.debug("registering_legacy_handlers")
    role.register(bot)
    atip.register(bot)
    aws.register(bot)
    secret.register(bot)
    webhook_helper.register(bot, scopes)
    incident_helper.register(bot)


def _register_legacy_slack_commands(registrar: SlackCommandRegistrar, logger: BoundLogger) -> None:
    sre.register_commands(registrar)
    dev.register_commands(registrar)
    logger.debug("legacy_slack_commands_registered", modules=["sre", "dev"])


def _start_scheduled_tasks(
    scheduler: SchedulerSettings,
    logger: BoundLogger,
    service_scopes: ServiceScopeOpener,
    queue: QueueSettings,
) -> threading.Event | None:
    # [scheduler] enabled is the run switch; Tier-2 leases are the duplicate-prevention
    # mechanism across replicas.
    if not scheduler.enabled:
        logger.info("scheduled_tasks_skipped", phase="scheduler", reason="scheduler_disabled")
        return None

    def register_jobs(registry: BackgroundJobRegistry) -> None:
        register_background_jobs(registry)
        register_queue_jobs(registry, queue)

    scheduled_tasks.init(register_jobs, service_scopes)
    stop_event = cast(threading.Event | None, scheduled_tasks.run_continuously())
    logger.info("scheduled_tasks_started", phase="scheduler", jobs=scheduled_tasks.job_count())
    return stop_event


def _stop_scheduled_tasks(stop_event: threading.Event | None) -> None:
    if stop_event is None:
        return
    stop_event.set()


def _start_queue_consumer(
    settings: QueueSettings, service_scopes: ServiceScopeOpener, logger: BoundLogger
) -> ConsumerHost | None:
    def queue() -> QueueService:
        with service_scopes.create_scope() as resolver:
            return resolver.get(QueueService)

    def claims() -> IdempotencyStore:
        return build_idempotency_store(
            record_ttl_seconds=settings.dedup_ttl_seconds, in_progress_ttl_seconds=settings.visibility_timeout_seconds
        )

    return start_queue_host(settings, lambda: collect_queue_handlers(get_plugin_manager(), logger), queue, claims, logger)


async def _stop_queue_consumer(host: ConsumerHost | None) -> None:
    if host is not None:
        await host.stop()


def _initialize_security_services(
    settings: SecuritySettings,
    logger: BoundLogger,
) -> None:
    """Pre-initialize JWT/JWKS security infrastructure at startup.

    If [security] lists no issuers the application starts in a degraded state:
    authenticated endpoints will return 500 at runtime. The configuration phase
    already logged the security_setting_weakened warning, so the warmup is skipped.
    """
    log = logger.bind(phase="security")
    log.debug("security_services_initialization_started")
    issuer_config = settings.issuer_config
    if issuer_config:
        get_jwks_manager().warmup()
    log.info(
        "security_services_initialized",
        issuer_count=len(issuer_config),
    )


def _initialize_directory_provider(
    app: FastAPI,
    directory_settings: DirectorySettings,
    logger: BoundLogger,
) -> None:
    """Build, warm up, and store the directory provider on app.state."""
    log = logger.bind(phase="directory")
    log.debug("directory_provider_initialization_started")

    directory_provider = get_directory_provider()

    if directory_settings.require_startup_warmup:
        warmup = directory_provider.warmup()
        if not warmup.is_success:
            log.error("directory_provider_initialization_failed", error=warmup.message)
            raise RuntimeError(f"directory_warmup_failed: {warmup.message}")

    app.state.directory_provider = directory_provider
    log.info("directory_provider_initialized", warmup=directory_settings.require_startup_warmup)


def _initialize_translation_service(pm: FeaturePluginManager, logger: BoundLogger) -> TranslationService:
    """Collect the plugins' i18n resources, then initialize and health-check the translation service.

    Plugins must already be loaded so every feature's locale path is included.
    """
    i18n_registry = I18nResourceRegistry()
    call_hook_per_plugin(pm, "register_i18n_resources", logger, registry=i18n_registry)
    log = logger.bind(phase="i18n")
    log.debug("i18n_resources_collected", resource_count=i18n_registry.get_resource_count())

    translation_service = get_translation_service()
    i18n_resources = i18n_registry.list_specs()

    # Add default core locales path as required resource
    app_root = Path(__file__).resolve().parents[1]
    core_locales_path = app_root / "locales"
    if core_locales_path.exists():
        core_resource = I18nResourceSpec(
            owner="core",
            path=str(core_locales_path),
            required=True,
            format="yaml",
            domain="core",
        )
        all_resources = [core_resource] + i18n_resources
    else:
        all_resources = i18n_resources

    init_result = translation_service.initialize(resources=all_resources, strict=True)
    if not init_result.is_success:
        log.error("i18n_initialization_failed", error=init_result.message)
        raise RuntimeError(f"i18n initialization failed: {init_result.message}")

    health_result = translation_service.health_check()
    if not health_result.is_success:
        log.error("i18n_healthcheck_failed", error=health_result.message)
        raise RuntimeError(f"i18n health check failed: {health_result.message}")

    log.info(
        "i18n_initialized",
        resource_count=len(all_resources),
        locale_count=len(translation_service.translator.get_available_locales()),
    )
    return translation_service


def load_provisioned_content(
    pm: FeaturePluginManager,
    registry: svcs.Registry,
    logger: BoundLogger,
    settings: ContentSettings,
    app_directory: Path,
) -> None:
    """Load every enabled plugin's content kinds from the content root and register the catalogue.

    A disabled plugin is skipped by the per-plugin hook call, so its directory is never read.
    Each problem is logged once as a CRITICAL ``content_load_failed`` naming the kind, file and
    field, never the input value; the error is then re-raised and stops startup.
    """
    loader = ContentLoader(
        settings.resolved_root(app_directory),
        max_file_bytes=settings.max_file_bytes,
        max_items_per_kind=settings.max_items_per_kind,
    )
    call_hook_per_plugin(pm, "register_content_kinds", logger, registrar=loader)
    try:
        catalogue = loader.load()
    except ContentLoadError as error:
        for problem in error.problems:
            logger.critical(
                "content_load_failed", kind=problem.kind, file=problem.file, field=problem.field, reason=problem.message
            )
        raise
    registry.register_value(ContentCatalogue, catalogue)


def build_lifespan(configuration: HostConfiguration) -> Callable[[FastAPI], AbstractAsyncContextManager[dict[str, object]]]:
    """Return the app lifespan bound to the configuration the app factory loaded."""

    @svcs.fastapi.lifespan
    async def lifespan(app: FastAPI, registry: svcs.Registry) -> AsyncGenerator[None]:
        async with asynccontextmanager(_serve)(app, registry, configuration):
            yield

    return lifespan


async def _serve(app: FastAPI, registry: svcs.Registry, configuration: HostConfiguration) -> AsyncGenerator[None]:
    # Phase 1 (configuration) ran in the app factory: the files are installed and every host
    # slice is validated. This phase only reads what it loaded.
    host = configuration.host_info
    server_settings = configuration.server
    security_settings = configuration.security
    directory_settings = configuration.directory
    sre_ops_settings = configuration.sre_ops
    logger = _get_logger_from_app()

    app.state.host_info = host
    app.state.logger = logger
    registry.register_value(HostInfo, host)

    logger.info("application_startup", phase="startup")
    # Phase 2: build every core service once; a failing factory stops startup here.
    await initialize_core_services(registry, logger)
    service_scopes = SvcsServiceScopeOpener(registry)

    _initialize_security_services(security_settings, logger)
    _initialize_directory_provider(app, directory_settings, logger)

    slack_transport = configuration.slack_transport
    app.state.slack_provider = get_slack_provider(
        enabled=slack_transport.enabled,
        socket_mode=slack_transport.socket_mode,
        command_prefix=slack_transport.command_prefix,
    )

    pm = get_plugin_manager()
    reset_plugin_built_slices()
    # Any plugin that fails to load stops startup here, before the app serves.
    enabled_plugins = load_plugins(pm, configuration.disabled_plugins, logger.bind(phase="plugin_loading"))
    registry.register_value(EnabledPlugins, enabled_plugins)
    # An enabled plugin whose required vendor or capability is not configured stops startup here.
    systems = read_configured_systems()
    resolve_plugin_requirements(pm, logger.bind(phase="plugin_requirements"), systems)
    # The permissions enabled plugins declare; a malformed or conflicting declaration stops startup here.
    permissions_logger = logger.bind(phase="permissions")
    initialize_authorization(collect_permissions(pm, permissions_logger), registry, permissions_logger)

    # Content kinds are known once the enabled plugins are loaded; an invalid file stops startup here.
    load_provisioned_content(pm, registry, logger.bind(phase="content_loading"), get_content_settings(), CONFIG_DIR.parent)

    translation_service = _initialize_translation_service(pm, logger)
    # Capabilities word their messages through the Translator contract, resolved from the registry.
    register_translator(registry, translation_service)
    # Inject translation service into all platform providers and their formatters
    # before command registration so help-text translations work at startup.
    app.state.slack_provider.set_translator(translation_service.translator)
    app.state.slack_provider.set_scope_opener(service_scopes)
    # Phase 4: each capability's extension point is collected and initialized once, before
    # any feature registers; a declaration, ordering or initialize failure stops startup here.
    run_extension_points(pm, registry, service_scopes, logger)
    # Phase 5: Register feature commands, routes, and run startup warmup.
    # Providers now have the translator set, so description_key translations
    # resolve correctly at registration time.
    register_feature_integrations(
        app=app,
        logger=logger,
        systems=systems,
        slack_provider=app.state.slack_provider,
    )
    _log_plugin_configuration_summary(logger)
    # Legacy sre and dev subcommands must be in the provider's registry before
    # initialize_app binds the root slash commands.
    _register_legacy_slack_commands(app.state.slack_provider, logger)

    app.state.slack_provider.initialize_app()
    if app.state.slack_provider and getattr(app.state.slack_provider, "app", None):
        logger.debug("slack_provider_app_available")
        slack_app = cast(App, app.state.slack_provider.app)
        # Every request is checked against [slack.tenant] before any listener runs.
        install_slack_tenant_guard(slack_app, get_slack_settings().tenant)
        _register_legacy_handlers(slack_app, logger, service_scopes)
        app.state.bot = slack_app
        app.state.socket_mode_handler = app.state.slack_provider.socket_mode_handler
        if sre_ops_settings.SRE_OPS_CHANNEL_ID:
            app.state.bot.client.chat_postMessage(
                channel=sre_ops_settings.SRE_OPS_CHANNEL_ID,
                text="SRE Bot has started up and is ready to receive commands.",
            )
        if server_settings.sre_test_channel_id:
            app.state.bot.client.chat_postMessage(
                channel=server_settings.sre_test_channel_id,
                text="SRE Bot has started up in test mode.",
            )
    else:
        logger.warning("slack_provider_app_unavailable", reason="initialization_failed")
        app.state.bot = None
        app.state.socket_mode_handler = None

    # Only a provider with a Bolt app (Slack enabled and initialised) has a transport to start.
    if app.state.slack_provider.app:
        start_slack_result = app.state.slack_provider.start()
        if not start_slack_result.is_success:
            logger.warning(
                "slack_provider_start_failed",
                error=start_slack_result.message,
            )
    else:
        logger.debug("slack_provider_start_skipped", reason="slack_disabled")

    # Phase 6 starts the scheduler alongside the transports, never through one of them.
    app.state.scheduled_stop_event = _start_scheduled_tasks(configuration.scheduler, logger, service_scopes, configuration.queue)
    # The queue consumer starts after the scheduler and stops before it.
    app.state.queue_consumer = _start_queue_consumer(configuration.queue, service_scopes, logger)

    yield

    logger.info("application_shutdown")

    await _stop_queue_consumer(app.state.queue_consumer)
    _stop_scheduled_tasks(app.state.scheduled_stop_event)

    if app.state.slack_provider:
        app.state.slack_provider.stop()
