"""A leased interval job is due one interval after the fleet's last start, whatever the deploys in between.

Stub strategy: the schedule library is a MagicMock, so the callable each registration hands to
``every(...).seconds.do`` is captured and fired by hand as that replica's due check, on a
freezegun clock. ``get_lease_store`` is patched to hand out one LeaseStore per TTL over the real
in-memory conditional-write store, shared by every registry, as production caches one store per
TTL over the shared table: a registry is a replica, and a new registry over the same stores is a
replica started by a deploy. Scheduler settings are a stub with the hold margin (5 s) and the due
check (60 s), so the run lease's hold and the due record's life follow the approved formula.

Assertion rationale: runs are recorded with their clock time, so each case reads when the job ran
across replicas and restarts: once per interval from the fleet's last start, an overdue job once,
a failed or overlapping run consuming its interval, a store that cannot be read meaning not due,
and the jobs the due check leaves alone ticking as before.
"""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from freezegun import freeze_time
from freezegun.api import FrozenDateTimeFactory
from structlog.testing import capture_logs

from contracts.configuration import ConfigurationError
from contracts.coordination import ClaimOutcome, ClaimResult, LeaseStore, ReadFailurePolicy
from infrastructure.coordination import InMemoryConditionalWriteStore
from jobs.scheduled_tasks import _ScheduleBackgroundJobRegistry
from jobs.settings import SchedulerSettings

pytestmark = pytest.mark.unit

START = datetime(2026, 12, 18, 12, 0, 0)
MARGIN = 5
DUE_CHECK = 60
HOUR = timedelta(hours=1)
LEASE_TTL = timedelta(minutes=15)


class _Fleet:
    """Replicas sharing one lease store per TTL; each replica's due check is fired by hand."""

    def __init__(self, schedule_lib: MagicMock, clock: FrozenDateTimeFactory) -> None:
        self.schedule_lib = schedule_lib
        self.clock = clock
        self.stores: dict[int, LeaseStore] = {}
        self.runs: list[datetime] = []

    def store(self, ttl_seconds: int) -> LeaseStore:
        if ttl_seconds not in self.stores:
            self.stores[ttl_seconds] = LeaseStore(
                InMemoryConditionalWriteStore(record_ttl_seconds=86400, in_progress_ttl_seconds=ttl_seconds),
                read_failure_policy=ReadFailurePolicy.FAIL_CLOSED,
            )
        return self.stores[ttl_seconds]

    def recording_job(self, *, takes: timedelta = timedelta(seconds=1)) -> Callable[[], None]:
        def job() -> None:
            self.runs.append(datetime.now())
            self.clock.tick(takes)

        return job

    def replica(
        self, job: Callable[[], None], *, every: timedelta = HOUR, lease_ttl: timedelta | None = LEASE_TTL
    ) -> Callable[[], None]:
        """Register the job on a new replica and return the callable its scheduler would fire."""
        registry = _ScheduleBackgroundJobRegistry(service_scopes=MagicMock())
        registry.register_interval(job_name="people_google_import", every=every, job=job, lease_ttl=lease_ttl)
        fired: Callable[[], None] = self.schedule_lib.every.return_value.seconds.do.call_args.args[0]
        return fired

    def check_every_minute(self, replicas: list[Callable[[], None]], *, until: timedelta, gap_seconds: float = 1) -> None:
        """Fire each replica's due check once a minute, the second a moment after the first, until START + until."""
        while datetime.now() < START + until:
            tick = datetime.now()
            for offset, replica in enumerate(replicas):
                self.clock.move_to(tick + timedelta(seconds=offset * gap_seconds))
                replica()
            self.clock.move_to(tick + timedelta(seconds=DUE_CHECK))

    def offsets(self) -> list[timedelta]:
        return [run - START for run in self.runs]


@pytest.fixture
def schedule_lib() -> Iterator[MagicMock]:
    with patch("jobs.scheduled_tasks.schedule_lib") as lib:
        yield lib


@pytest.fixture
def clock() -> Iterator[FrozenDateTimeFactory]:
    with freeze_time(START) as frozen:
        assert isinstance(frozen, FrozenDateTimeFactory)
        yield frozen


@pytest.fixture
def fleet(schedule_lib: MagicMock, clock: FrozenDateTimeFactory) -> Iterator[_Fleet]:
    fleet = _Fleet(schedule_lib, clock)
    settings = MagicMock(lease_hold_margin_seconds=MARGIN, due_check_seconds=DUE_CHECK)
    with (
        patch("jobs.scheduled_tasks.get_lease_store", side_effect=fleet.store),
        patch("jobs.scheduled_tasks.get_scheduler_settings", return_value=settings),
    ):
        yield fleet


def test_a_leased_job_longer_than_the_due_check_is_checked_every_due_check_seconds(fleet: _Fleet) -> None:
    fleet.replica(fleet.recording_job())

    fleet.schedule_lib.every.assert_called_once_with(DUE_CHECK)


@pytest.mark.parametrize("every", [timedelta(seconds=30), timedelta(seconds=DUE_CHECK)])
def test_a_leased_job_not_longer_than_the_due_check_ticks_at_its_interval_with_no_due_record(
    fleet: _Fleet, every: timedelta
) -> None:
    """The queue relay (30 s) and the webhooks sweeper (60 s) keep their timing: only the run lease's store is built."""
    fleet.replica(fleet.recording_job(), every=every, lease_ttl=every)

    fleet.schedule_lib.every.assert_called_once_with(int(every.total_seconds()))
    assert set(fleet.stores) == {int(every.total_seconds())}


def test_two_replicas_run_the_job_once_per_interval(fleet: _Fleet) -> None:
    replicas = [fleet.replica(fleet.recording_job()) for _ in range(2)]

    fleet.check_every_minute(replicas, until=3 * HOUR)

    assert fleet.offsets() == [timedelta(0), HOUR, 2 * HOUR]


def test_a_deploy_does_not_restart_the_count(fleet: _Fleet) -> None:
    """Deploys at 10 and 40 minutes replace both replicas; the job still runs on the hour."""
    job = fleet.recording_job()
    fleet.check_every_minute([fleet.replica(job), fleet.replica(job)], until=timedelta(minutes=10))
    fleet.check_every_minute([fleet.replica(job), fleet.replica(job)], until=timedelta(minutes=40))
    fleet.check_every_minute([fleet.replica(job), fleet.replica(job)], until=2 * HOUR)

    assert fleet.offsets() == [timedelta(0), HOUR]


def test_the_due_record_is_named_for_the_job_and_lives_one_interval_less_the_margin(fleet: _Fleet) -> None:
    fleet.check_every_minute([fleet.replica(fleet.recording_job())], until=timedelta(seconds=1))

    due_ttl = int(HOUR.total_seconds()) - MARGIN
    assert due_ttl in fleet.stores
    assert fleet.stores[due_ttl].acquire("scheduler-due:people_google_import") is None


def test_an_overdue_job_runs_once_not_once_per_missed_interval(fleet: _Fleet, clock: FrozenDateTimeFactory) -> None:
    """The app was down five hours after a run; the first check after it returns runs the job once."""
    job = fleet.recording_job()
    fleet.check_every_minute([fleet.replica(job)], until=timedelta(seconds=1))
    clock.move_to(START + 5 * HOUR)

    fleet.check_every_minute([fleet.replica(job), fleet.replica(job)], until=5 * HOUR + timedelta(minutes=30))

    assert fleet.offsets() == [timedelta(0), 5 * HOUR]


def test_a_failed_run_waits_one_interval(fleet: _Fleet) -> None:
    """safe_run catches the failure; the next run is an interval after the failed one, not the next minute."""
    starts: list[datetime] = []

    def failing_job() -> None:
        starts.append(datetime.now())
        raise RuntimeError("directory unavailable")

    fleet.check_every_minute([fleet.replica(failing_job)], until=HOUR + timedelta(minutes=5))

    assert [start - START for start in starts] == [timedelta(0), HOUR]


def test_a_check_while_another_replica_runs_consumes_the_interval(fleet: _Fleet) -> None:
    """Another replica still holds the run lease from an overrunning run: this check skips, and the job waits the interval."""
    replica = fleet.replica(fleet.recording_job())
    overrunning = fleet.store(int(LEASE_TTL.total_seconds())).acquire("scheduler:people_google_import")
    assert overrunning is not None

    fleet.check_every_minute([replica], until=HOUR + timedelta(minutes=5))

    assert fleet.offsets() == [HOUR]


def test_a_due_record_the_store_cannot_read_means_not_due(fleet: _Fleet) -> None:
    """The due record fails closed like the run lease (reliability.md): an indeterminate claim runs nothing."""
    unreadable = MagicMock()
    unreadable.claim.return_value = ClaimOutcome(result=ClaimResult.INDETERMINATE)
    due_ttl = int(HOUR.total_seconds()) - MARGIN
    fleet.stores[due_ttl] = LeaseStore(unreadable, read_failure_policy=ReadFailurePolicy.FAIL_CLOSED)

    fleet.check_every_minute([fleet.replica(fleet.recording_job())], until=timedelta(minutes=5))

    assert fleet.runs == []


def test_the_handover_post_stays_inside_its_grace_window_across_a_deploy(fleet: _Fleet) -> None:
    """A 5-minute wall-clock job never goes more than one interval plus one due check without a run, deploy included."""
    every = timedelta(minutes=5)
    job = fleet.recording_job()
    fleet.check_every_minute([fleet.replica(job, every=every, lease_ttl=timedelta(minutes=4))], until=timedelta(minutes=12))
    fleet.check_every_minute(
        [fleet.replica(job, every=every, lease_ttl=timedelta(minutes=4)) for _ in range(2)], until=timedelta(minutes=40)
    )

    gaps = [later - earlier for earlier, later in pairwise(fleet.runs)]
    assert gaps
    assert max(gaps) <= every + timedelta(seconds=DUE_CHECK)
    assert len(fleet.runs) >= 7


def test_a_tier1_interval_job_keeps_its_interval_and_takes_no_record(fleet: _Fleet) -> None:
    fleet.replica(fleet.recording_job(), lease_ttl=None)

    fleet.schedule_lib.every.assert_called_once_with(int(HOUR.total_seconds()))
    assert fleet.stores == {}


def test_a_leased_daily_job_keeps_its_time_and_takes_only_its_run_lease(fleet: _Fleet) -> None:
    registry = _ScheduleBackgroundJobRegistry(service_scopes=MagicMock())
    registry.register_daily(job_name="upgrade", schedule="03:30", job=fleet.recording_job(), lease_ttl=LEASE_TTL)

    fleet.schedule_lib.every.return_value.day.at.assert_called_once_with("03:30")
    assert set(fleet.stores) == {int(LEASE_TTL.total_seconds())}


def test_the_scheduled_event_names_the_due_check(fleet: _Fleet) -> None:
    with capture_logs() as entries:
        fleet.replica(fleet.recording_job())

    (scheduled,) = [entry for entry in entries if entry["event"] == "background_job_scheduled"]
    assert scheduled["due_check_seconds"] == DUE_CHECK
    assert scheduled["every_seconds"] == int(HOUR.total_seconds())


def test_the_due_check_defaults_to_a_minute() -> None:
    assert SchedulerSettings().due_check_seconds == 60


@pytest.mark.parametrize("value", [0, -1])
def test_a_due_check_under_a_second_is_rejected(value: Any) -> None:
    with pytest.raises(ConfigurationError, match="greater than or equal to 1"):
        SchedulerSettings(due_check_seconds=value)


def test_a_run_never_starts_more_than_the_margin_before_its_interval(fleet: _Fleet) -> None:
    """A 61-second interval with one replica checking every 60 s: each run starts at least the interval less the margin after the last."""
    every = timedelta(seconds=61)
    fleet.check_every_minute([fleet.replica(fleet.recording_job(), every=every, lease_ttl=every)], until=timedelta(minutes=30))

    gaps = [later - earlier for earlier, later in pairwise(fleet.runs)]
    assert gaps
    assert min(gaps) >= every - timedelta(seconds=MARGIN)
    assert max(gaps) <= every + timedelta(seconds=DUE_CHECK)


@pytest.mark.parametrize(("margin", "due_check"), [(60, 60), (120, 60)])
def test_a_hold_margin_not_under_the_due_check_is_rejected(margin: int, due_check: int) -> None:
    """The margin bounds how early a due job may start; one at or above the due check would let it run every check."""
    with pytest.raises(ConfigurationError, match="lease_hold_margin_seconds"):
        SchedulerSettings(lease_hold_margin_seconds=margin, due_check_seconds=due_check)
