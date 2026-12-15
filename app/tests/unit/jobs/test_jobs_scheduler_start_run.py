"""Unit tests for the scheduler registry's run at start.

Stub strategy: a real ``schedule.Scheduler`` replaces the module-level schedule library in
jobs.scheduled_tasks, so registration, the start run and the next run time are the library's own;
freezegun fixes the clock, and a job that advances it stands for a run that takes time. The
scheduler thread is started with ``run_continuously`` against a patched ``run_pending`` and
``run_start_jobs`` that record their order and stop the loop.

Assertion rationale: a job that asks for a run at start runs once before the first poll and next
runs one interval after that run ends; a job that does not ask keeps its first run one interval
after registration; a failing start run is logged once by safe_run and stays scheduled; a leased
job cannot ask, because its start run would run a fleet-wide job once per deploy.
"""

import threading
from collections.abc import Iterator
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
import schedule
from freezegun import freeze_time
from freezegun.api import FrozenDateTimeFactory

from jobs import scheduled_tasks
from jobs.scheduled_tasks import _ScheduleBackgroundJobRegistry, run_continuously, run_start_jobs

pytestmark = pytest.mark.unit

START = datetime(2026, 12, 15, 12, 0, 0)
EVERY = timedelta(minutes=15)


@pytest.fixture
def scheduler() -> Iterator[schedule.Scheduler]:
    real = schedule.Scheduler()
    with patch.object(scheduled_tasks, "schedule_lib", real):
        yield real


@pytest.fixture
def clock() -> Iterator[FrozenDateTimeFactory]:
    with freeze_time(START) as frozen:
        yield frozen


def _registry() -> _ScheduleBackgroundJobRegistry:
    return _ScheduleBackgroundJobRegistry(service_scopes=MagicMock(name="scope_opener"))


def test_a_job_that_asks_runs_once_at_start_and_next_one_interval_after_that_run_ends(
    scheduler: schedule.Scheduler, clock: FrozenDateTimeFactory
) -> None:
    """The run takes 30 seconds, so the next run is the interval counted from its end."""
    runs: list[datetime] = []

    def job() -> None:
        runs.append(datetime.now())
        clock.tick(timedelta(seconds=30))

    _registry().register_interval(job_name="cache", every=EVERY, job=job, run_at_start=True)
    run_start_jobs()

    assert runs == [START]
    assert scheduler.get_next_run() == START + timedelta(seconds=30) + EVERY


def test_a_job_that_does_not_ask_first_runs_one_interval_after_registration(
    scheduler: schedule.Scheduler, clock: FrozenDateTimeFactory
) -> None:
    job = MagicMock(__name__="job", __module__=__name__)

    _registry().register_interval(job_name="sweep", every=EVERY, job=job)
    run_start_jobs()

    job.assert_not_called()
    assert scheduler.get_next_run() == START + EVERY


def test_only_the_jobs_that_ask_run_at_start(scheduler: schedule.Scheduler, clock: FrozenDateTimeFactory) -> None:
    started = MagicMock(__name__="started", __module__=__name__)
    waiting = MagicMock(__name__="waiting", __module__=__name__)
    registry = _registry()

    registry.register_interval(job_name="cache", every=EVERY, job=started, run_at_start=True)
    registry.register_interval(job_name="sweep", every=timedelta(minutes=5), job=waiting)
    run_start_jobs()

    started.assert_called_once_with()
    waiting.assert_not_called()


def test_a_failing_start_run_is_logged_once_and_the_job_stays_scheduled(
    scheduler: schedule.Scheduler, clock: FrozenDateTimeFactory
) -> None:
    def job() -> None:
        raise RuntimeError("organisation unreachable")

    _registry().register_interval(job_name="cache", every=EVERY, job=job, run_at_start=True)
    with patch.object(scheduled_tasks, "logger") as logger:
        run_start_jobs()

    logger.error.assert_called_once()
    assert logger.error.call_args.args == ("safe_run_error",)
    assert len(scheduler.get_jobs()) == 1
    assert scheduler.get_next_run() == START + EVERY


def test_a_leased_job_cannot_ask_for_a_run_at_start(scheduler: schedule.Scheduler) -> None:
    job = MagicMock(__name__="job", __module__=__name__)

    with pytest.raises(ValueError, match="run_at_start"):
        _registry().register_interval(
            job_name="migration", every=EVERY, job=job, lease_ttl=timedelta(minutes=10), run_at_start=True
        )

    assert scheduler.get_jobs() == []


@pytest.mark.parametrize("run_at_start", [True, False])
def test_the_scheduled_event_says_whether_the_job_runs_at_start(scheduler: schedule.Scheduler, run_at_start: bool) -> None:
    job = MagicMock(__name__="job", __module__=__name__)

    with patch.object(scheduled_tasks, "logger") as logger:
        _registry().register_interval(job_name="cache", every=EVERY, job=job, run_at_start=run_at_start)

    assert logger.debug.call_args.kwargs["run_at_start"] is run_at_start


def test_the_scheduler_thread_runs_the_start_jobs_before_its_first_poll() -> None:
    """The poll stops the loop once the test holds the stop event, so no poll runs after the patches end."""
    calls: list[str] = []
    stops: list[threading.Event] = []
    stopped = threading.Event()

    def poll() -> None:
        calls.append("run_pending")
        if stops:
            stops[0].set()
            stopped.set()

    with (
        patch.object(scheduled_tasks, "run_start_jobs", side_effect=lambda: calls.append("run_start_jobs")),
        patch.object(scheduled_tasks.schedule, "run_pending", side_effect=poll),
    ):
        stops.append(run_continuously(interval=0))
        assert stopped.wait(timeout=5)

    assert calls[:2] == ["run_start_jobs", "run_pending"]
    assert calls.count("run_start_jobs") == 1
