"""The incident.response plugin registers the incident list rebuild as a leased daily job unless its mode is off.

The hookimpl is called directly with a recording registry that keeps every daily
registration; the settings come from the installed ci configuration files with
the mode, schedule and lease set through their environment overrides.
Assertions are on what reaches the registry (job name, schedule, lease), since
the scheduler adapter's own behaviour is covered by the jobs tests; the stale
nudge's daily registration is filtered out by its name.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest

from contracts.services import ServiceScopeOpener
from features.incident.response import plugin
from features.incident.response.settings import get_incident_response_settings
from tests.factories.services import FakeServiceScopeOpener

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class _Daily:
    job_name: str
    schedule: str
    job: Callable[[], None]
    lease_ttl: timedelta | None


class _RecordingRegistry:
    """A BackgroundJobRegistry that keeps each daily registration; interval jobs have their own tests."""

    def __init__(self) -> None:
        self.daily: list[_Daily] = []
        self._scopes = FakeServiceScopeOpener({})

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return self._scopes

    def register_daily(
        self, *, job_name: str, schedule: str, job: Callable[[], None], lease_ttl: timedelta | None = None
    ) -> None:
        self.daily.append(_Daily(job_name, schedule, job, lease_ttl))

    def register_interval(self, **_: Any) -> None:
        return

    def rebuilds(self) -> list[_Daily]:
        return [entry for entry in self.daily if entry.job_name == plugin.LIST_REBUILD_JOB_NAME]


@pytest.fixture(autouse=True)
def _fresh_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for key in ("LIST_REBUILD_MODE", "LIST_REBUILD_SCHEDULE", "LIST_REBUILD_LEASE_TTL_SECONDS"):
        monkeypatch.delenv(f"INCIDENT_RESPONSE__{key}", raising=False)
    get_incident_response_settings.cache_clear()
    yield
    get_incident_response_settings.cache_clear()


def test_mode_off_registers_no_rebuild() -> None:
    """The base configuration leaves the mode off: only the stale nudge is registered daily."""
    registry = _RecordingRegistry()

    plugin.register_background_jobs(registry)

    assert registry.rebuilds() == []
    assert [entry.job_name for entry in registry.daily] == [plugin.STALE_NUDGE_JOB_NAME]


@pytest.mark.parametrize("mode", ["dry_run", "apply"])
def test_a_run_mode_registers_one_leased_daily_job(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    """Either run mode registers the job at the base schedule with the base lease."""
    monkeypatch.setenv("INCIDENT_RESPONSE__LIST_REBUILD_MODE", mode)
    registry = _RecordingRegistry()

    plugin.register_background_jobs(registry)

    (rebuild,) = registry.rebuilds()
    assert (rebuild.schedule, rebuild.lease_ttl) == ("07:00", timedelta(seconds=600))


def test_the_schedule_and_lease_come_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """An environment's own schedule and lease reach the registry unchanged."""
    monkeypatch.setenv("INCIDENT_RESPONSE__LIST_REBUILD_MODE", "apply")
    monkeypatch.setenv("INCIDENT_RESPONSE__LIST_REBUILD_SCHEDULE", "05:30")
    monkeypatch.setenv("INCIDENT_RESPONSE__LIST_REBUILD_LEASE_TTL_SECONDS", "900")
    registry = _RecordingRegistry()

    plugin.register_background_jobs(registry)

    (rebuild,) = registry.rebuilds()
    assert (rebuild.schedule, rebuild.lease_ttl) == ("05:30", timedelta(seconds=900))
