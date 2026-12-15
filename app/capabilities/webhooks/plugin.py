"""Webhooks capability: inbound webhook deliveries turned into typed events for features.

Holds the package's hookimpls, register_requirements first. Registration is
startup-driven and side effect free at import time: only decorated hookimpls
are defined here (decisions/plugins.md).
"""

from datetime import timedelta
from pathlib import Path

import structlog
from fastapi import FastAPI

from capabilities.webhooks.entrypoints.http_admin import ADMIN_PERMISSION
from capabilities.webhooks.entrypoints.http_admin import router as admin_router
from capabilities.webhooks.entrypoints.instance_upgrade_job import run_instance_upgrade
from capabilities.webhooks.entrypoints.sender_groups_job import run_sender_groups_refresh
from capabilities.webhooks.hookspecs import WebhooksSpecs
from capabilities.webhooks.schemas import sender_kinds_content_kind
from capabilities.webhooks.service import WebhookExtensions, initialize_extensions
from capabilities.webhooks.settings import UpgradeMode, WebhooksSettings, get_webhooks_settings
from contracts.content import ContentKindRegistrar
from contracts.i18n.resources import I18nResourceRegistrar, I18nResourceSpec
from contracts.plugins.extension_points import ExtensionPoint, ExtensionPointRegistrar
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.security import Permission, PermissionAction, PermissionLevel

logger = structlog.get_logger()

SENDER_GROUPS_JOB_NAME = "webhooks_sender_groups_refresh"
UPGRADE_JOB_NAME = "webhooks_instance_upgrade"


@hookimpl
def register_requirements() -> list[Requirement]:
    """Declare each vendor or capability capabilities.webhooks cannot run without; none yet."""
    return []


@hookimpl
def register_permissions() -> list[Permission]:
    """Declare webhooks.admin, the control plane's one permission: granted by a role, a write, not privileged."""
    return [Permission(ADMIN_PERMISSION, PermissionLevel.ROLE, PermissionAction.WRITE, privileged=False)]


@hookimpl
def register_routes(app: FastAPI) -> None:
    """Mount the control plane's /api/v1/webhooks routes; the /hook ingress stays unmounted."""
    app.include_router(admin_router)


@hookimpl
def register_content_kinds(registrar: ContentKindRegistrar) -> None:
    """Register the sender kinds, optional until the first kinds ship."""
    registrar.register(sender_kinds_content_kind())


@hookimpl
def register_i18n_resources(registry: I18nResourceRegistrar) -> None:
    """Register the capability's catalogue: the bot's own wording, such as the fallback header."""
    registry.register(
        I18nResourceSpec(
            owner="capabilities.webhooks",
            path=str(Path(__file__).parent / "locales"),
            required=False,
            format="yaml",
            domain="webhooks",
        )
    )


@hookimpl
def register_extension_points(registrar: ExtensionPointRegistrar) -> None:
    """Declare the event-consumer extension point; an empty point is valid (the poster serves)."""
    registrar.declare(ExtensionPoint(specs=WebhooksSpecs, provides=WebhookExtensions, initialize=initialize_extensions))


@hookimpl
def register_background_jobs(registry: BackgroundJobRegistry) -> None:
    """Register the sender-groups refresh when an account group is listed, and the instance upgrade unless it is off.

    The refresh runs once at start, so a new replica's sender floor reads the organisation within seconds
    of a deploy instead of using the configured list alone for one interval.
    """
    settings = get_webhooks_settings()
    if settings.sns_sender_account_groups:
        registry.register_interval(
            job_name=SENDER_GROUPS_JOB_NAME,
            every=timedelta(minutes=settings.sns_sender_groups_refresh_minutes),
            job=run_sender_groups_refresh,
            run_at_start=True,
        )
    _register_instance_upgrade(registry, settings)


def _register_instance_upgrade(registry: BackgroundJobRegistry, settings: WebhooksSettings) -> None:
    """Register the leased instance upgrade job unless its mode is off (TODO(TASK-37.6.2): delete)."""
    if settings.upgrade_mode is UpgradeMode.OFF:
        logger.debug("webhooks_instance_upgrade_not_registered", reason="upgrade_mode_off")
        return

    scopes = registry.service_scopes
    apply = settings.upgrade_mode is UpgradeMode.APPLY

    def webhooks_instance_upgrade() -> None:
        run_instance_upgrade(scopes, apply=apply)

    registry.register_interval(
        job_name=UPGRADE_JOB_NAME,
        every=timedelta(minutes=settings.upgrade_interval_minutes),
        job=webhooks_instance_upgrade,
        lease_ttl=timedelta(seconds=settings.upgrade_lease_ttl_seconds),
    )
