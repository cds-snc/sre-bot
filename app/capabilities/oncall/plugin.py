"""The oncall plugin: its hookimpls.

The entry point names this module, not the package, so features and packages may import
``capabilities.oncall.api`` while the plugin itself stays protected (decisions/plugins.md).
Registration is startup-driven and side effect free at import time.
"""

from pathlib import Path

from fastapi import FastAPI

from capabilities.oncall.domain import MANAGE_PERMISSION
from capabilities.oncall.entrypoints.handover_post import register_handover_post_job
from capabilities.oncall.entrypoints.http_admin import router as admin_router
from capabilities.oncall.entrypoints.slack import register_commands
from contracts.i18n.resources import I18nResourceRegistrar, I18nResourceSpec
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.security import Permission, PermissionAction, PermissionLevel
from contracts.slack.registrar import SlackCommandRegistrar


@hookimpl
def register_requirements() -> tuple[Requirement, ...]:
    """Declare no requirement: the self-managed source needs no vendor, Opsgenie is optional.

    The rotation commands need no Slack requirement either: the host calls ``register_slack_commands``
    only when the Slack transport runs, which itself requires ``[slack.tenant]``.
    """
    return ()


@hookimpl
def register_permissions() -> list[Permission]:
    """Declare oncall.rotation.manage: swap any shift and record anyone's time off; granted by a role, a write, not privileged."""
    return [Permission(MANAGE_PERMISSION, PermissionLevel.ROLE, PermissionAction.WRITE, privileged=False)]


@hookimpl
def register_routes(app: FastAPI) -> None:
    """Mount /api/v1/oncall: swaps and declared time off of the self-managed rotations."""
    app.include_router(admin_router)


@hookimpl
def register_background_jobs(registry: BackgroundJobRegistry) -> None:
    """Register the handover post when a rotation file has an enabled post (a leased five-minute job)."""
    register_handover_post_job(registry)


@hookimpl
def register_slack_commands(registrar: SlackCommandRegistrar) -> None:
    """Register the ``/sre rotations`` commands: view, swap and time off."""
    register_commands(registrar)


@hookimpl
def register_i18n_resources(registry: I18nResourceRegistrar) -> None:
    """Register the capability's catalogue: the ``/sre rotations`` help, view and replies."""
    registry.register(
        I18nResourceSpec(
            owner="capabilities.oncall",
            path=str(Path(__file__).parent / "locales"),
            required=True,
            format="yaml",
            domain="oncall",
        )
    )
