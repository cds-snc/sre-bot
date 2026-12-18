"""Unit tests for the jobs init() registers through the scheduler registry.

Stub strategy: the registry class in jobs.scheduled_tasks is replaced by a
recording BackgroundJobRegistry, so init() is observed only through the calls
it makes on the registry: the job name, the cadence, the schedule and the
lease TTL of each host and legacy job. The scheduler settings are the real
defaults (a 1800 s shared Tier-2 TTL). One test drives the real registry instead,
with the schedule library mocked and the lease store an in-memory LeaseStore,
to show the lease key a legacy job runs under.

Assertion rationale: init() must hand every job to the registry, which applies
the safe_run boundary and the lease, so the recorded registrations are the
whole schedule; the lease keys must stay scheduler:<job_name> so a lease held
by the previous deploy is still honoured.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest

from contracts.coordination import LeaseStore, ReadFailurePolicy
from contracts.services import ServiceScopeOpener
from infrastructure.coordination import InMemoryConditionalWriteStore
from jobs import scheduled_tasks
from jobs.scheduled_tasks import init

pytestmark = pytest.mark.unit

DEFAULT_TTL = timedelta(seconds=1800)


@dataclass(frozen=True)
class Registration:
    job_name: str
    cadence: str
    when: timedelta | str
    lease_ttl: timedelta | None
    job: Callable[[], None]
    run_at_start: bool = False


class RecordingRegistry:
    """BackgroundJobRegistry that records registrations instead of scheduling them."""

    def __init__(self, service_scopes: ServiceScopeOpener) -> None:
        self._service_scopes = service_scopes
        self.registrations: list[Registration] = []

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return self._service_scopes

    def register_daily(
        self, *, job_name: str, schedule: str, job: Callable[[], None], lease_ttl: timedelta | None = None
    ) -> None:
        self.registrations.append(Registration(job_name, "daily", schedule, lease_ttl, job))

    def register_interval(
        self,
        *,
        job_name: str,
        every: timedelta,
        job: Callable[[], None],
        lease_ttl: timedelta | None = None,
        run_at_start: bool = False,
    ) -> None:
        self.registrations.append(Registration(job_name, "interval", every, lease_ttl, job, run_at_start))


@pytest.fixture
def registries() -> Iterator[list[RecordingRegistry]]:
    built: list[RecordingRegistry] = []

    def build(service_scopes: ServiceScopeOpener) -> RecordingRegistry:
        registry = RecordingRegistry(service_scopes)
        built.append(registry)
        return registry

    with patch.object(scheduled_tasks, "_ScheduleBackgroundJobRegistry", side_effect=build):
        yield built


def _by_name(registry: RecordingRegistry) -> dict[str, Registration]:
    return {registration.job_name: registration for registration in registry.registrations}


def test_init_registers_every_host_and_legacy_job_through_the_registry(
    registries: list[RecordingRegistry],
) -> None:
    """init() registers four jobs, each with its cadence and tier."""
    init(MagicMock(), MagicMock())

    (registry,) = registries
    registered = {(r.job_name, r.cadence, r.when, r.lease_ttl) for r in registry.registrations}
    assert registered == {
        ("scheduler_heartbeat", "interval", timedelta(minutes=5), None),
        ("integration_healthchecks", "interval", timedelta(minutes=5), None),
        ("provision_aws_identity_center", "interval", timedelta(hours=2), DEFAULT_TTL),
        ("spending_generate_spending_data", "daily", "00:00", DEFAULT_TTL),
    }
    jobs = _by_name(registry)
    assert jobs["scheduler_heartbeat"].job is scheduled_tasks.scheduler_heartbeat
    assert jobs["integration_healthchecks"].job is scheduled_tasks.integration_healthchecks
    assert jobs["provision_aws_identity_center"].job is scheduled_tasks.provision_aws_identity_center


def test_no_host_or_legacy_job_asks_for_a_run_at_start(registries: list[RecordingRegistry]) -> None:
    """Each host and legacy job keeps its first run one interval after registration."""
    init(MagicMock(), MagicMock())

    (registry,) = registries
    assert [r.job_name for r in registry.registrations if r.run_at_start] == []


def test_plugin_jobs_register_on_the_same_registry_after_the_host_jobs(
    registries: list[RecordingRegistry],
) -> None:
    """The plugin callback receives the one registry, built with the host's scope opener, once the host jobs are in."""
    service_scopes = MagicMock(name="scope_opener")
    seen: list[tuple[RecordingRegistry, int]] = []

    def register_plugin_jobs(registry: RecordingRegistry) -> None:
        seen.append((registry, len(registry.registrations)))

    init(register_plugin_jobs, service_scopes)

    (registry,) = registries
    assert seen == [(registry, 4)]
    assert registry.service_scopes is service_scopes


def test_a_legacy_job_runs_under_its_unchanged_lease_key() -> None:
    """Through the real registry, provision_aws_identity_center leases scheduler:provision_aws_identity_center for 1800 s.

    One LeaseStore per TTL, as production caches them: the run lease's (1800 s) and the
    due record's (2 h less the margin). The run is gated by its due record, so the first
    check runs it and leaves the run lease held under the unchanged key.
    """
    stores: dict[int, LeaseStore] = {}

    def store_for(ttl_seconds: int) -> LeaseStore:
        return stores.setdefault(
            ttl_seconds,
            LeaseStore(
                InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=ttl_seconds),
                read_failure_policy=ReadFailurePolicy.FAIL_CLOSED,
            ),
        )

    body = MagicMock(__name__="provision_aws_identity_center", __module__="jobs.scheduled_tasks")

    with (
        patch.object(scheduled_tasks, "schedule_lib") as schedule_lib,
        patch.object(scheduled_tasks, "get_lease_store", side_effect=store_for) as get_lease_store,
        patch.object(scheduled_tasks, "provision_aws_identity_center", body),
    ):
        builders: dict[tuple[int, ...], MagicMock] = {}
        schedule_lib.every.side_effect = lambda *interval: builders.setdefault(interval, MagicMock())
        init(MagicMock(), MagicMock())
        (provision_registration,) = builders[(60,)].seconds.do.call_args_list
        provision_run = provision_registration.args[0]

        provision_run()
        provision_run()

    body.assert_called_once_with()
    get_lease_store.assert_any_call(1800)
    assert stores[1800].acquire("scheduler:provision_aws_identity_center") is None
