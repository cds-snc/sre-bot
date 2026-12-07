"""One run of the incident list rebuild job, as the plugin registers it.

The job is taken from a recording registry, so the run under test is the
scheduled one. Its scope opener is a fake resolving a counting in-memory record
store seeded with stored incidents and the configured tenants; the sheet port is
substituted at the response provider with the in-memory list projection. The
real runner runs over them. Assertions are on the scopes opened and closed and
on the rows the projection holds, which is what the mode controls; the report
itself is covered by the runner's tests.
"""

from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems
from features.incident.core.adapters import slack
from features.incident.core.adapters.in_memory import InMemoryIncidentListProjection
from features.incident.response import plugin, providers
from features.incident.response.settings import get_incident_response_settings
from tests.factories.incident import FakeConfiguredSystems
from tests.factories.legacy_upgrade import TENANTS, end_state_item, records_with
from tests.factories.services import FakeServiceScopeOpener

pytestmark = pytest.mark.unit


class _RebuildRegistry:
    """A BackgroundJobRegistry over ``scopes`` that keeps the list rebuild's daily job."""

    def __init__(self, scopes: FakeServiceScopeOpener) -> None:
        self._scopes = scopes
        self.job: Callable[[], None] | None = None

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return self._scopes

    def register_daily(self, *, job_name: str, job: Callable[[], None], **_: Any) -> None:
        if job_name == plugin.LIST_REBUILD_JOB_NAME:
            self.job = job

    def register_interval(self, **_: Any) -> None:
        return


@pytest.fixture(autouse=True)
def _fresh_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("INCIDENT_RESPONSE__LIST_REBUILD_MODE", raising=False)
    monkeypatch.setattr(slack, "get_slack_settings", lambda: SimpleNamespace(tenant=SimpleNamespace(team_id="T0SLACK")))
    get_incident_response_settings.cache_clear()
    yield
    get_incident_response_settings.cache_clear()


@pytest.fixture
def sheet(monkeypatch: pytest.MonkeyPatch) -> InMemoryIncidentListProjection:
    projection = InMemoryIncidentListProjection()
    monkeypatch.setattr(providers, "incident_list_rebuild", lambda: projection)
    return projection


def _job(monkeypatch: pytest.MonkeyPatch, mode: str, scopes: FakeServiceScopeOpener) -> Callable[[], None]:
    monkeypatch.setenv("INCIDENT_RESPONSE__LIST_REBUILD_MODE", mode)
    registry = _RebuildRegistry(scopes)
    plugin.register_background_jobs(registry)
    assert registry.job is not None
    return registry.job


def _scopes() -> FakeServiceScopeOpener:
    return FakeServiceScopeOpener(
        {RecordStore: records_with(end_state_item("inc-a")), ConfiguredSystems: FakeConfiguredSystems(TENANTS)}
    )


def test_a_dry_run_opens_one_scope_and_writes_no_row(
    monkeypatch: pytest.MonkeyPatch, sheet: InMemoryIncidentListProjection
) -> None:
    """The run reads and plans inside one scope; the sheet keeps no row."""
    scopes = _scopes()

    _job(monkeypatch, "dry_run", scopes)()

    assert (scopes.opened, scopes.closed, sheet.rows) == (1, 1, [])


def test_an_apply_writes_the_rows(monkeypatch: pytest.MonkeyPatch, sheet: InMemoryIncidentListProjection) -> None:
    """The stored incident gets its row, keyed by its id."""
    scopes = _scopes()

    _job(monkeypatch, "apply", scopes)()

    assert [row[10] for row in sheet.rows] == ["inc-a"]
    assert (scopes.opened, scopes.closed) == (1, 1)


def test_a_failed_resolution_propagates_and_still_closes_the_scope(
    monkeypatch: pytest.MonkeyPatch, sheet: InMemoryIncidentListProjection
) -> None:
    """The job has no handler of its own: the scheduler's error boundary logs the failure once."""
    scopes = FakeServiceScopeOpener({ConfiguredSystems: FakeConfiguredSystems(TENANTS)})

    with pytest.raises(LookupError):
        _job(monkeypatch, "apply", scopes)()

    assert (scopes.opened, scopes.closed) == (1, 1)
