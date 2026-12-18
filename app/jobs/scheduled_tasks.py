import asyncio
import json
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import httpx
import schedule
from structlog import get_logger

from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.services import ServiceScopeOpener
from features.incident.core.adapters import google_docs as incident_drive
from infrastructure.coordination import get_lease_store, run_if_leased
from integrations import maxmind
from integrations.opsgenie import build_opsgenie_client, classify_opsgenie_error, get_opsgenie_settings
from jobs.settings import get_scheduler_settings
from modules.aws import identity_center, spending
from packages.aws_platform.adapters.identity_center import build_identity_center_adapter

logger = get_logger()
schedule_lib = schedule
# Tag on the schedule job of every registration that asked for a run at start.
_RUN_AT_START_TAG = "run_at_start"


class _ScheduleBackgroundJobRegistry(BackgroundJobRegistry):
    """Adapter that binds every scheduled job, host-owned, legacy or a plugin's, to the schedule library."""

    def __init__(self, service_scopes: ServiceScopeOpener) -> None:
        self._service_scopes = service_scopes

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        """The service scope opener jobs use to resolve contracts per run."""
        return self._service_scopes

    def register_daily(
        self,
        *,
        job_name: str,
        schedule: str,
        job: Callable[[], None],
        lease_ttl: timedelta | None = None,
    ) -> None:
        job_to_run, min_hold = _leased_or_plain(job_name, job, lease_ttl, every=timedelta(days=1))
        schedule_lib.every().day.at(schedule).do(safe_run(job_to_run))
        logger.debug(
            "background_job_scheduled",
            job_name=job_name,
            cadence="daily",
            schedule=schedule,
            lease_ttl_seconds=_seconds(lease_ttl),
            lease_min_hold_seconds=_seconds(min_hold),
        )

    def register_interval(
        self,
        *,
        job_name: str,
        every: timedelta,
        job: Callable[[], None],
        lease_ttl: timedelta | None = None,
        run_at_start: bool = False,
    ) -> None:
        if run_at_start and lease_ttl is not None:
            raise ValueError(f"run_at_start is for Tier-1 jobs only; leased job {job_name} cannot ask for it")
        job_to_run, min_hold = _leased_or_plain(job_name, job, lease_ttl, every=every)
        tick = every
        due_check: timedelta | None = None
        if lease_ttl is not None:
            check = timedelta(seconds=get_scheduler_settings().due_check_seconds)
            if every > check:
                job_to_run = _when_due(job_name, job_to_run, every=every)
                tick = due_check = check
        scheduled = schedule_lib.every(int(tick.total_seconds())).seconds.do(safe_run(job_to_run))
        if run_at_start:
            scheduled.tag(_RUN_AT_START_TAG)
        logger.debug(
            "background_job_scheduled",
            job_name=job_name,
            cadence="interval",
            every_seconds=int(every.total_seconds()),
            due_check_seconds=_seconds(due_check),
            lease_ttl_seconds=_seconds(lease_ttl),
            lease_min_hold_seconds=_seconds(min_hold),
            run_at_start=run_at_start,
        )


def run_start_jobs() -> None:
    """Run once each job registered with run_at_start; Job.run counts its next run from the end of this one.

    The scheduler thread calls it before its first poll. Each job is already wrapped in safe_run, so a
    failing start run is logged once and the job stays scheduled.
    """
    for scheduled in schedule_lib.get_jobs(_RUN_AT_START_TAG):
        scheduled.run()


def _seconds(ttl: timedelta | None) -> int | None:
    return None if ttl is None else int(ttl.total_seconds())


def _leased_or_plain(
    job_name: str, job: Callable[[], None], lease_ttl: timedelta | None, *, every: timedelta
) -> tuple[Callable[[], None], timedelta | None]:
    """Return the job as is (Tier-1) or wrapped in a lease named scheduler:<job_name> (Tier-2), with its hold.

    The TTL is the job's own, never the scheduler default; one under a second is
    rejected here, at registration, so a bad value fails startup instead of a run.
    A Tier-2 lease is held after a short run for min(TTL, every - margin), the
    margin being [scheduler] lease_hold_margin_seconds (decisions/reliability.md);
    `every` is one day for a daily job, so its hold is its TTL. A leased interval
    not above the margin leaves no room for a hold and is rejected here too.
    """
    if lease_ttl is None:
        return job, None
    ttl_seconds = int(lease_ttl.total_seconds())
    if ttl_seconds < 1:
        raise ValueError(f"lease_ttl for {job_name} must be at least one second, got {lease_ttl}")
    margin = timedelta(seconds=get_scheduler_settings().lease_hold_margin_seconds)
    if every <= margin:
        raise ValueError(f"interval of leased job {job_name} must be longer than the lease hold margin {margin}, got {every}")
    min_hold = min(timedelta(seconds=ttl_seconds), every - margin)
    lock_store = get_lease_store(ttl_seconds)

    def leased() -> None:
        run_if_leased(lock_store, f"scheduler:{job_name}", job, min_hold=min_hold)

    # safe_run logs the module and name of the job it wraps.
    leased.__module__ = job.__module__
    leased.__name__ = getattr(job, "__name__", "leased_job")
    return leased, min_hold


def _when_due(job_name: str, job: Callable[[], None], *, every: timedelta) -> Callable[[], None]:
    """Return the leased job gated by its due record, so it runs about one interval after the fleet's last start.

    The due record `scheduler-due:<job_name>` is a lease of interval - [scheduler]
    lease_hold_margin_seconds that is acquired on a due check and never released: while
    it lives the job is not due, on any replica, across deploys. A run therefore starts
    at most the margin early and at most one due check late; the margin keeps the
    whole-second expiry and the replicas' unaligned checks from pushing every run a
    check later, which would drift the cadence by up to a check per interval. A check that acquires it
    runs the leased job, whose run lease still keeps two runs apart; a run that fails, or
    finds the run lease held, still consumes the interval. An overdue job runs once. A
    store that cannot be read fails closed, so the job is not due (decisions/reliability.md).
    """
    margin = get_scheduler_settings().lease_hold_margin_seconds
    due_store = get_lease_store(int(every.total_seconds()) - margin)
    due_key = f"scheduler-due:{job_name}"

    def when_due() -> None:
        if due_store.acquire(due_key) is None:
            return
        job()

    # safe_run logs the module and name of the job it wraps.
    when_due.__module__ = job.__module__
    when_due.__name__ = getattr(job, "__name__", "due_job")
    return when_due


def safe_run(job: Callable[..., Any]) -> Callable[..., None]:
    def wrapper(*args: Any, **kwargs: Any) -> None:
        try:
            job(*args, **kwargs)
        except Exception as e:
            # The one log of a failed run, traceback included (decisions/reliability.md).
            logger.error(
                "safe_run_error",
                exc_info=e,
                error=str(e),
                module=job.__module__,
                function=job.__name__,
                arguments=kwargs,
                job_args=args,
            )

    return wrapper


def init(register_plugin_jobs: Callable[[BackgroundJobRegistry], None], service_scopes: ServiceScopeOpener) -> None:
    """Initialize the scheduled tasks.

    Every job, host-owned, legacy or a plugin's, registers through one registry, which
    applies the safe_run boundary and, for a Tier-2 job, the lease.

    Args:
        register_plugin_jobs: Called once with the scheduler registry so feature
            plugins register their recurring jobs.
        service_scopes: Opener the registry exposes so jobs open a service scope per run.
    """
    logger.debug("initializing_scheduled_tasks", module="scheduled_tasks", function="init")

    registry = _ScheduleBackgroundJobRegistry(service_scopes)
    registry.register_interval(job_name="scheduler_heartbeat", every=timedelta(minutes=5), job=scheduler_heartbeat)
    registry.register_interval(job_name="integration_healthchecks", every=timedelta(minutes=5), job=integration_healthchecks)

    # Legacy Tier-2 jobs share the scheduler's default TTL until TASK-65 moves each to its feature.
    # Each body is idempotent; the lease only avoids duplicate cross-replica runs.
    legacy_lease_ttl = timedelta(seconds=get_scheduler_settings().default_tier2_lease_ttl_seconds)
    registry.register_interval(
        job_name="provision_aws_identity_center",
        every=timedelta(hours=2),
        job=provision_aws_identity_center,
        lease_ttl=legacy_lease_ttl,
    )
    registry.register_daily(
        job_name="spending_generate_spending_data",
        schedule="00:00",
        job=spending.execute_spending_data_update_job,
        lease_ttl=legacy_lease_ttl,
    )

    register_plugin_jobs(registry)


def scheduler_heartbeat():
    logger.info("running_scheduler_heartbeat", module="scheduled_tasks", time=time.ctime())


def _opsgenie_healthcheck() -> bool:
    """Probe Opsgenie with one services listing; the scheduler thread runs it with one asyncio.run.

    Not configured or a classified failure is unhealthy; unexpected exceptions propagate to the
    per-check handler. TASK-127 decides whether this probe survives.
    """
    return asyncio.run(_probe_opsgenie())


async def _probe_opsgenie() -> bool:
    settings = get_opsgenie_settings()
    if settings.tenant is None:
        logger.warning("opsgenie_not_configured")
        return False
    try:
        async with build_opsgenie_client(settings) as client:
            response = await client.get("/v1/services")
            response.raise_for_status()
            body = response.json()
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        status, error_code, _ = classify_opsgenie_error(exc)
        logger.error("opsgenie_healthcheck_error", status=status.value, error_code=error_code)
        return False
    healthy = isinstance(body, dict) and "data" in body
    logger.info("opsgenie_healthcheck_success", status="healthy" if healthy else "unhealthy")
    return healthy


def integration_healthchecks():
    """Run integration healthchecks."""
    logger.info("running_integration_healthchecks", module="scheduled_tasks", time=time.ctime())
    healthchecks: dict[str, Callable[[], bool]] = {
        "google_drive": incident_drive.incident_drive_healthcheck,
        "maxmind": lambda: maxmind.get_maxmind_client().healthcheck().is_success,
        "opsgenie": _opsgenie_healthcheck,
        "aws": lambda: build_identity_center_adapter().healthcheck().is_success,
    }
    for key, healthcheck in healthchecks.items():
        try:
            healthy = healthcheck()
        except Exception as exc:
            logger.error(
                "integration_healthcheck_result",
                module="scheduled_tasks",
                integration=key,
                result="unhealthy",
                error=str(exc),
            )
            continue
        if not healthy:
            logger.error(
                "integration_healthcheck_result",
                module="scheduled_tasks",
                integration=key,
                result="unhealthy",
            )
        else:
            logger.info(
                "integration_healthcheck_result",
                module="scheduled_tasks",
                integration=key,
                result="healthy",
            )


def provision_aws_identity_center():
    """Provision AWS Identity Center"""
    logger.info("provisioning_aws_identity_center", module="scheduled_tasks")
    identity_center.synchronize(
        enable_user_create=False,
        enable_membership_create=True,
        enable_membership_delete=True,
    )


def job_count() -> int:
    """Return how many jobs the scheduler currently holds."""
    return len(schedule.get_jobs())


def run_continuously(interval=1):
    """Continuously run, while executing pending jobs at each
    elapsed time interval.
    @return cease_continuous_run: threading. Event which can
    be set to cease continuous run. Please note that it is
    *intended behavior that run_continuously() does not run
    missed jobs*. For example, if you've registered a job that
    should run every minute and you set a continuous run
    interval of one hour then your job won't be run 60 times
    at each interval but only once.
    """
    cease_continuous_run = threading.Event()

    class ScheduleThread(threading.Thread):
        @classmethod
        def run(cls):
            run_start_jobs()
            while not cease_continuous_run.is_set():
                schedule.run_pending()
                time.sleep(interval)

    continuous_thread = ScheduleThread()
    continuous_thread.start()
    return cease_continuous_run
