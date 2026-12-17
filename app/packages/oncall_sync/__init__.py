"""On-call sync feature package.

Polls each configured on-call schedule every 5 minutes and updates the
matching messaging user groups so they mirror the current on-call users.
For each schedule, each rotation gets its own single-user group, and the
schedule itself gets an aggregate group containing all on-call users across
its rotations. Missing user groups are created automatically. The job runs
whenever at least one schedule is configured in ``rotations.json`` or one
self-managed rotation is loaded by the on-call capability.

Business logic lives in ``service.py`` and is platform-neutral; concrete
vendor adapters live under ``adapters/``. Swapping OpsGenie or Slack is a
``providers.py`` change.
"""

import asyncio
from datetime import timedelta

from capabilities.oncall.api import configured_rotations
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.services import ServiceScopeOpener
from packages.oncall_sync.settings import get_oncall_schedules

SYNC_INTERVAL = timedelta(minutes=5)


def _run_oncall_sync(scopes: ServiceScopeOpener) -> None:
    """Entry point for the scheduled job: one sync run in one service scope, bridged with one asyncio.run."""
    # Deferred: plugin __init__ stays import-light (decisions/plugins.md).
    from packages.oncall_sync.providers import build_oncall_sync_service  # noqa: PLC0415

    with scopes.create_scope() as services:
        asyncio.run(build_oncall_sync_service(services).sync_all())


@hookimpl
def register_requirements() -> tuple[Requirement, ...]:
    """Require the Slack tenant and user token and the Opsgenie tenant: the sync reads one and writes user groups in the other."""
    return (Requirement("slack.tenant"), Requirement("slack.user_token"), Requirement("opsgenie.tenant"))


@hookimpl
def register_background_jobs(registry: BackgroundJobRegistry) -> None:
    """Register the recurring on-call sync job; each run opens its own service scope."""

    if not get_oncall_schedules() and not configured_rotations():
        return
    scopes = registry.service_scopes

    def oncall_sync() -> None:
        _run_oncall_sync(scopes)

    registry.register_interval(
        job_name="oncall_sync",
        every=SYNC_INTERVAL,
        job=oncall_sync,
    )


@hookimpl
def startup_warmup(logger) -> None:
    """Log effective configuration at startup."""

    schedules = get_oncall_schedules()
    user_rotations = configured_rotations()
    rotation_count = sum(len(s.rotations) for s in schedules)
    logger.debug(
        "oncall_sync_settings_loaded",
        sync_interval_seconds=int(SYNC_INTERVAL.total_seconds()),
        schedule_count=len(schedules),
        rotation_count=rotation_count,
        user_rotation_count=len(user_rotations),
    )
    if not schedules and not user_rotations:
        logger.warning(
            "oncall_sync_no_schedules",
            hint="Add on-call schedules or user rotations to activate.",
        )


__all__ = ["register_background_jobs", "startup_warmup"]
