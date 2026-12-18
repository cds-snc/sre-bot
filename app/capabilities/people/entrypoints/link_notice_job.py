"""The link notice job: registration from the [people] slice, and one run in one scope and event loop.

Registered as a leased interval job (decisions/reliability.md, Tier-2) when ``link_notice_mode`` is
apply and a Slack tenant is configured; the first run is one interval after registration. A run logs
one report of counts, never a name or a Slack id (decisions/observability.md): at WARNING when a
notice closed undeliverable, at ERROR when the bot's own Slack token was refused (the run stops and
every notice stays due), without raising, so the scheduler's error boundary logs nothing twice. A
failed store read or a run past its deadline also logs one ERROR. The deadline is
``run_deadline_seconds`` of the lease.
"""

import asyncio
import time
from collections.abc import Coroutine
from dataclasses import asdict
from datetime import timedelta
from typing import Any

import structlog

from capabilities.people.interfaces import DirectMessages
from capabilities.people.providers import build_link_notice_sender
from capabilities.people.service import LINK_NOTICE_JOB, LinkNoticeReport, run_deadline_seconds
from capabilities.people.settings import LinkNoticeMode, PeopleSettings, get_people_settings
from contracts.operations import OperationResult
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem

logger = structlog.get_logger(__name__)


async def _bounded(
    run: Coroutine[Any, Any, OperationResult[LinkNoticeReport]], deadline_s: float
) -> OperationResult[LinkNoticeReport] | None:
    try:
        async with asyncio.timeout(deadline_s):
            return await run
    except TimeoutError:
        return None


def _log_report(report: LinkNoticeReport, duration_s: float) -> None:
    if report.stopped == "operator_fault":
        # TODO(TASK-231): announce the token fault once in the SRE ops channel through the shared operator notice.
        log = logger.error
    elif report.undeliverable:
        log = logger.warning
    else:
        log = logger.info
    log("people_link_notice_run", duration_s=duration_s, **asdict(report))


def run_link_notices(
    scopes: ServiceScopeOpener, *, messages: DirectMessages | None = None, deadline_s: float | None = None
) -> None:
    """Send the due link notices once and log the run's report.

    ``messages`` replaces the bot's Slack direct messages and ``deadline_s`` the bound taken from the
    configured lease.
    """
    deadline_s = deadline_s or run_deadline_seconds(get_people_settings().link_notice_lease_ttl_seconds)
    started = time.monotonic()
    with scopes.create_scope() as services:
        sender = build_link_notice_sender(services, messages=messages)
        if sender is None:
            logger.error("people_link_notice_failed", reason="no_slack_tenant")
            return
        result = asyncio.run(_bounded(sender.run(), deadline_s))
    duration_s = round(time.monotonic() - started, 3)
    if result is None:
        logger.error("people_link_notice_timed_out", deadline_s=deadline_s, duration_s=duration_s)
        return
    if not result.is_success or result.data is None:
        logger.error("people_link_notice_failed", status=result.status.value, error_code=result.error_code, duration_s=duration_s)
        return
    _log_report(result.data, duration_s)


def register_link_notice_job(registry: BackgroundJobRegistry, settings: PeopleSettings | None = None) -> bool:
    """Register the job when the link notice is in apply and a Slack tenant is configured; whether it was registered."""
    settings = settings or get_people_settings()
    if settings.link_notice_mode is not LinkNoticeMode.APPLY:
        logger.debug("people_link_notice_not_registered", reason="mode_off")
        return False
    scopes = registry.service_scopes
    with scopes.create_scope() as services:
        tenant = services.get(ConfiguredSystems).tenants().get(WorkplaceSystem.SLACK)
    if not tenant:
        logger.warning("people_link_notice_not_registered", reason="no_slack_tenant")
        return False

    def people_link_notice() -> None:
        run_link_notices(scopes)

    registry.register_interval(
        job_name=LINK_NOTICE_JOB,
        every=timedelta(seconds=settings.link_notice_interval_seconds),
        job=people_link_notice,
        lease_ttl=timedelta(seconds=settings.link_notice_lease_ttl_seconds),
    )
    return True
