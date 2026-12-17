"""The Google Directory import job: registration from the [people] slice, and one run in one scope and event loop.

Registered as a leased interval job (decisions/reliability.md, Tier-2) when ``google_import_mode``
is not off and a Google tenant is configured; the first run is one interval after registration.
A run logs one report of counts (decisions/observability.md): at WARNING when a write failed or the
deactivation guard held, and one ERROR when the listing or the identity read failed, without raising,
so the scheduler's error boundary logs nothing twice. A run is bounded by ``run_deadline_seconds`` of
its lease (decisions/reliability.md): past it the run is cut off, logged at ERROR, and the next run
starts over.
"""

import asyncio
import time
from collections.abc import Coroutine
from dataclasses import asdict
from datetime import timedelta
from typing import Any

import structlog

from capabilities.directory.api import DirectoryProvider
from capabilities.people.providers import build_google_import
from capabilities.people.service import GOOGLE_IMPORT_JOB, ImportReport, run_deadline_seconds
from capabilities.people.settings import ImportMode, PeopleSettings, get_people_settings
from contracts.operations import OperationResult
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem

logger = structlog.get_logger(__name__)


async def _bounded(
    run: Coroutine[Any, Any, OperationResult[ImportReport]], deadline_s: float
) -> OperationResult[ImportReport] | None:
    try:
        async with asyncio.timeout(deadline_s):
            return await run
    except TimeoutError:
        return None


def run_google_import(
    scopes: ServiceScopeOpener,
    *,
    apply: bool,
    directory: DirectoryProvider | None = None,
    deadline_s: float | None = None,
) -> None:
    """Run the import once and log its report; ``directory`` replaces the configured directory.

    ``deadline_s`` replaces the bound taken from the configured lease.
    """
    deadline_s = deadline_s or run_deadline_seconds(get_people_settings().google_import_lease_ttl_seconds)
    started = time.monotonic()
    with scopes.create_scope() as services:
        result = asyncio.run(_bounded(build_google_import(services, directory=directory).run(apply=apply), deadline_s))
    duration_s = round(time.monotonic() - started, 3)
    if result is None:
        logger.error("people_google_import_timed_out", applied=apply, deadline_s=deadline_s, duration_s=duration_s)
        return
    if not result.is_success or result.data is None:
        logger.error(
            "people_google_import_failed",
            status=result.status.value,
            error_code=result.error_code,
            applied=apply,
            duration_s=duration_s,
        )
        return
    report = asdict(result.data)
    if result.data.guard_tripped:
        logger.warning(
            "people_import_deactivation_guard",
            would_deactivate=result.data.would_deactivate,
            max_deactivations=get_people_settings().google_import_max_deactivations,
            kept=result.data.listed
            - result.data.skipped_guest
            - result.data.skipped_non_human
            - result.data.skipped_other_tenant,
        )
    log = logger.warning if result.data.failed else logger.info
    log("people_google_import_run", duration_s=duration_s, **report)


def register_google_import_job(registry: BackgroundJobRegistry, settings: PeopleSettings | None = None) -> bool:
    """Register the import unless its mode is off or no Google tenant is configured; whether it was registered."""
    settings = settings or get_people_settings()
    if settings.google_import_mode is ImportMode.OFF:
        logger.debug("people_google_import_not_registered", reason="mode_off")
        return False
    scopes = registry.service_scopes
    with scopes.create_scope() as services:
        tenant = services.get(ConfiguredSystems).tenants().get(WorkplaceSystem.GOOGLE)
    if not tenant:
        logger.warning("people_google_import_not_registered", reason="no_google_tenant")
        return False
    apply = settings.google_import_mode is ImportMode.APPLY

    def people_google_import() -> None:
        run_google_import(scopes, apply=apply)

    registry.register_interval(
        job_name=GOOGLE_IMPORT_JOB,
        every=timedelta(minutes=settings.google_import_interval_minutes),
        job=people_google_import,
        lease_ttl=timedelta(seconds=settings.google_import_lease_ttl_seconds),
    )
    return True
