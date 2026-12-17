"""The Slack account import job: registration from the [people] slice, and one run in one scope and event loop.

Registered as a leased interval job (decisions/reliability.md, Tier-2) when ``slack_import_mode`` is
not off and a Slack tenant is configured; the first run is one interval after registration. A run
logs one report of counts, never an email, a name or a Slack id (decisions/observability.md): at
WARNING when a write failed, the deactivation guard held, the listing carried Enterprise ids with no
Enterprise org configured, or the sso_email source's confirmation has lapsed; one ERROR when the
listing or a read failed or the run passed its deadline, without raising, so the scheduler's error
boundary logs nothing twice. The deadline is ``run_deadline_seconds`` of the lease.
"""

import asyncio
import time
from collections.abc import Coroutine
from dataclasses import asdict
from datetime import timedelta
from typing import Any

import structlog

from capabilities.people.adapters.slack import SlackWorkspace
from capabilities.people.interfaces import SlackMembers
from capabilities.people.providers import build_slack_import
from capabilities.people.service import SLACK_IMPORT_JOB, SlackImportReport, run_deadline_seconds
from capabilities.people.settings import ImportMode, PeopleSettings, get_people_settings
from contracts.operations import OperationResult
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem

logger = structlog.get_logger(__name__)


async def _bounded(
    run: Coroutine[Any, Any, OperationResult[SlackImportReport]], deadline_s: float
) -> OperationResult[SlackImportReport] | None:
    try:
        async with asyncio.timeout(deadline_s):
            return await run
    except TimeoutError:
        return None


def _log_report(report: SlackImportReport, duration_s: float) -> None:
    settings = get_people_settings()
    if report.enterprise_unconfigured:
        logger.warning("people_slack_import_enterprise_unconfigured", reason="enterprise_ids_without_enterprise_org")
    if report.guard_tripped:
        logger.warning(
            "people_import_deactivation_guard",
            platform="slack",
            would_deactivate=report.would_deactivate,
            max_deactivations=settings.slack_import_max_deactivations,
        )
    if report.link_unconfirmed_source:
        logger.warning(
            "people_sso_email_source_unconfirmed",
            platform="slack",
            reconfirm_days=settings.sso_email_reconfirm_days,
            blocked=report.link_unconfirmed_source,
        )
    noisy = report.failed or report.guard_tripped or report.enterprise_unconfigured
    log = logger.warning if noisy else logger.info
    log("people_slack_import_run", duration_s=duration_s, **asdict(report))


def run_slack_import(
    scopes: ServiceScopeOpener,
    *,
    apply: bool,
    members: SlackMembers | None = None,
    workspace: SlackWorkspace | None = None,
    deadline_s: float | None = None,
) -> None:
    """Run the import once and log its report.

    ``members`` replaces the bot's listing, ``workspace`` the [slack.tenant] entry and ``deadline_s``
    the bound taken from the configured lease.
    """
    deadline_s = deadline_s or run_deadline_seconds(get_people_settings().slack_import_lease_ttl_seconds)
    started = time.monotonic()
    with scopes.create_scope() as services:
        job = build_slack_import(services, members=members, workspace=workspace)
        if job is None:
            logger.error("people_slack_import_failed", reason="no_slack_workspace", applied=apply)
            return
        result = asyncio.run(_bounded(job.run(apply=apply), deadline_s))
    duration_s = round(time.monotonic() - started, 3)
    if result is None:
        logger.error("people_slack_import_timed_out", applied=apply, deadline_s=deadline_s, duration_s=duration_s)
        return
    if not result.is_success or result.data is None:
        logger.error(
            "people_slack_import_failed",
            status=result.status.value,
            error_code=result.error_code,
            applied=apply,
            duration_s=duration_s,
        )
        return
    _log_report(result.data, duration_s)


def register_slack_import_job(registry: BackgroundJobRegistry, settings: PeopleSettings | None = None) -> bool:
    """Register the import unless its mode is off or no Slack tenant is configured; whether it was registered."""
    settings = settings or get_people_settings()
    if settings.slack_import_mode is ImportMode.OFF:
        logger.debug("people_slack_import_not_registered", reason="mode_off")
        return False
    scopes = registry.service_scopes
    with scopes.create_scope() as services:
        tenant = services.get(ConfiguredSystems).tenants().get(WorkplaceSystem.SLACK)
    if not tenant:
        logger.warning("people_slack_import_not_registered", reason="no_slack_tenant")
        return False
    apply = settings.slack_import_mode is ImportMode.APPLY

    def people_slack_import() -> None:
        run_slack_import(scopes, apply=apply)

    registry.register_interval(
        job_name=SLACK_IMPORT_JOB,
        every=timedelta(minutes=settings.slack_import_interval_minutes),
        job=people_slack_import,
        lease_ttl=timedelta(seconds=settings.slack_import_lease_ttl_seconds),
    )
    return True
