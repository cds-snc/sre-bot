"""Behaviour tests for the Slack import job: when the people plugin registers it, what one run logs, and its time bound.

Registration runs the plugin's hookimpl against a recording registry whose scopes resolve a fixed
service mapping (configured systems, the in-memory records store), with the mode set through its
environment name. A run uses the same scopes and a fake member listing, and structlog's capture
shows the single report it logs holds counts, never an email, a name or a Slack id. A listing slower
than the run's deadline is cut off and logged, for this job and for the Google import alike; the
cut-off run returns only once the call already running in a worker thread has finished, so the job
never returns, logs or lets its lease go while that call can still write.
"""

import asyncio
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.directory.adapters.in_memory import InMemoryDirectoryProvider
from capabilities.people import plugin
from capabilities.people.adapters.slack import SlackWorkspace
from capabilities.people.domain import SlackMember
from capabilities.people.entrypoints.google_import_job import run_google_import
from capabilities.people.entrypoints.slack_import_job import run_slack_import
from capabilities.people.service import run_deadline_seconds
from capabilities.people.settings import get_people_settings
from contracts.operations import OperationResult
from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from infrastructure.records.in_memory import InMemoryRecordStore
from server.configured_systems import StaticConfiguredSystems
from tests.factories.services import FakeServiceScopeOpener

pytestmark = pytest.mark.unit

TEAM = "T0001"
WORKSPACE = SlackWorkspace(team_id=TEAM, enterprise_id=None)


@dataclass(frozen=True)
class _Registration:
    job_name: str
    every: timedelta
    lease_ttl: timedelta | None
    run_at_start: bool


def _scopes(tenants: dict[WorkplaceSystem, str] | None = None) -> FakeServiceScopeOpener:
    return FakeServiceScopeOpener(
        {
            ConfiguredSystems: StaticConfiguredSystems({WorkplaceSystem.SLACK: TEAM} if tenants is None else tenants),
            RecordStore: InMemoryRecordStore(),
        }
    )


class _Registry:
    def __init__(self, scopes: FakeServiceScopeOpener) -> None:
        self.registrations: list[_Registration] = []
        self._scopes = scopes

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return self._scopes

    def register_daily(self, **kwargs: Any) -> None:
        raise AssertionError(f"unexpected daily job {kwargs}")

    def register_interval(
        self,
        *,
        job_name: str,
        every: timedelta,
        job: Callable[[], None],
        lease_ttl: timedelta | None = None,
        run_at_start: bool = False,
    ) -> None:
        self.registrations.append(_Registration(job_name, every, lease_ttl, run_at_start))


class _Members:
    def __init__(self, members: list[SlackMember], *, delay_s: float = 0.0) -> None:
        self.members = members
        self.delay_s = delay_s

    async def list_members(self) -> OperationResult[list[SlackMember]]:
        await asyncio.sleep(self.delay_s)
        return OperationResult.success(data=list(self.members))


@pytest.fixture(autouse=True)
def _clear_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A fresh [people] slice per test, with an email key secret so the runs key emails."""
    monkeypatch.setenv("PEOPLE__EMAIL_KEY_SECRET", "a-test-email-key-secret-of-32-chars!")
    get_people_settings.cache_clear()
    yield
    get_people_settings.cache_clear()


def test_the_default_mode_registers_no_slack_job() -> None:
    registry = _Registry(_scopes())

    plugin.register_background_jobs(registry)

    assert registry.registrations == []


def _apply(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Slack import's apply, with the link notice it needs on."""
    monkeypatch.setenv("PEOPLE__SLACK_IMPORT_MODE", "apply")
    monkeypatch.setenv("PEOPLE__LINK_NOTICE_MODE", "apply")
    monkeypatch.setenv("PEOPLE__LINK_NOTICE_CONTACT_CHANNEL", "C0CONTACT")


@pytest.mark.parametrize("mode", ["dry_run", "apply"])
def test_a_run_mode_registers_one_hourly_leased_slack_job(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    if mode == "apply":
        _apply(monkeypatch)
    else:
        monkeypatch.setenv("PEOPLE__SLACK_IMPORT_MODE", mode)
    registry = _Registry(_scopes())

    plugin.register_background_jobs(registry)

    slack_jobs = [registration for registration in registry.registrations if registration.job_name == "people.slack_import"]
    assert slack_jobs == [_Registration("people.slack_import", timedelta(minutes=60), timedelta(seconds=900), False)]


def test_without_a_slack_tenant_the_job_is_not_registered_and_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    _apply(monkeypatch)
    registry = _Registry(_scopes(tenants={WorkplaceSystem.GOOGLE: "C1"}))

    with capture_logs() as logs:
        plugin.register_background_jobs(registry)

    assert registry.registrations == []
    (logged,) = [log for log in logs if log["event"] == "people_slack_import_not_registered"]
    assert (logged["reason"], logged["log_level"]) == ("no_slack_tenant", "warning")


def test_a_slack_run_logs_one_report_of_counts_without_personal_data() -> None:
    members = _Members([SlackMember(user_id="U0042", team_id=TEAM, display_name="Person Number 1", email="p1@example.test")])

    with capture_logs() as logs:
        run_slack_import(_scopes(), apply=True, members=members, workspace=WORKSPACE)

    (report,) = [log for log in logs if log["event"] == "people_slack_import_run"]
    assert (report["created"], report["applied"], report["log_level"]) == (1, True, "info")
    values = " ".join(str(value) for value in report.values())
    assert "@" not in values and "Person Number" not in values and "U0042" not in values


def test_a_slack_run_past_its_deadline_is_cut_off_and_logged() -> None:
    members = _Members([], delay_s=1.0)

    with capture_logs() as logs:
        run_slack_import(_scopes(), apply=True, members=members, workspace=WORKSPACE, deadline_s=0.05)

    (timed_out,) = [log for log in logs if log["event"] == "people_slack_import_timed_out"]
    assert timed_out["log_level"] == "error" and timed_out["deadline_s"] == 0.05


class _SlowDirectory(InMemoryDirectoryProvider):
    finished = False

    def list_users(self, *args: Any, **kwargs: Any) -> Any:
        time.sleep(0.3)
        self.finished = True
        return super().list_users(*args, **kwargs)


def test_a_google_run_past_its_deadline_returns_only_after_its_in_flight_call_and_is_logged() -> None:
    scopes = _scopes(tenants={WorkplaceSystem.GOOGLE: "C0123abc"})
    directory = _SlowDirectory(users=[])

    with capture_logs() as logs:
        run_google_import(scopes, apply=True, directory=directory, deadline_s=0.05)

    assert directory.finished
    (timed_out,) = [log for log in logs if log["event"] == "people_google_import_timed_out"]
    assert timed_out["log_level"] == "error"


def test_a_run_deadline_leaves_a_margin_under_the_lease() -> None:
    assert run_deadline_seconds(900) == 840
    assert run_deadline_seconds(60) == 54
