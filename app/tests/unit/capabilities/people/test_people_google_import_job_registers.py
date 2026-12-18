"""Behaviour tests for the Google import job: when the people plugin registers it, and what one run logs.

Registration runs the plugin's hookimpl against a recording registry whose scopes resolve a fixed
service mapping (configured systems, the in-memory records store), with the mode set through its
environment name. A run uses the same scopes and the directory's in-memory fake, and structlog's
capture shows the single report it logs holds counts, never an email or a name.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.directory.adapters.in_memory import InMemoryDirectoryProvider
from capabilities.directory.api import DirectoryUser
from capabilities.people import plugin
from capabilities.people.entrypoints.google_import_job import run_google_import
from capabilities.people.settings import get_people_settings
from contracts.operations import OperationResult, OperationStatus
from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from infrastructure.records.in_memory import InMemoryRecordStore
from server.configured_systems import StaticConfiguredSystems
from tests.factories.services import FakeServiceScopeOpener

pytestmark = pytest.mark.unit

TENANT = "C0123abc"


@dataclass(frozen=True)
class _Registration:
    job_name: str
    every: timedelta
    lease_ttl: timedelta | None
    run_at_start: bool


def _scopes(tenants: dict[WorkplaceSystem, str] | None = None) -> FakeServiceScopeOpener:
    return FakeServiceScopeOpener(
        {
            ConfiguredSystems: StaticConfiguredSystems({WorkplaceSystem.GOOGLE: TENANT} if tenants is None else tenants),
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


@pytest.fixture(autouse=True)
def _clear_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A fresh [people] slice per test, with an email key secret so the runs key emails."""
    monkeypatch.setenv("PEOPLE__EMAIL_KEY_SECRET", "a-test-email-key-secret-of-32-chars!")
    get_people_settings.cache_clear()
    yield
    get_people_settings.cache_clear()


def test_the_default_mode_registers_nothing() -> None:
    registry = _Registry(_scopes())

    plugin.register_background_jobs(registry)

    assert registry.registrations == []


@pytest.mark.parametrize("mode", ["dry_run", "apply"])
def test_a_run_mode_registers_one_hourly_leased_job(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    """Leased, and without a run at start: its first run is one interval after registration."""
    monkeypatch.setenv("PEOPLE__GOOGLE_IMPORT_MODE", mode)
    registry = _Registry(_scopes())

    plugin.register_background_jobs(registry)

    assert registry.registrations == [_Registration("people.google_import", timedelta(minutes=60), timedelta(seconds=900), False)]


def test_without_a_google_tenant_the_job_is_not_registered_and_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PEOPLE__GOOGLE_IMPORT_MODE", "apply")
    registry = _Registry(_scopes(tenants={WorkplaceSystem.SLACK: "T1"}))

    with capture_logs() as logs:
        plugin.register_background_jobs(registry)

    assert registry.registrations == []
    (logged,) = [log for log in logs if log["event"] == "people_google_import_not_registered"]
    assert (logged["reason"], logged["log_level"]) == ("no_google_tenant", "warning")


def _user(n: int, **fields: Any) -> DirectoryUser:
    values: dict[str, Any] = {
        "email": f"user{n}@example.test",
        "provider_user_id": f"10000{n}",
        "display_name": f"Person Number {n}",
        "is_active": True,
        "tenant_id": TENANT,
    }
    return DirectoryUser(**(values | fields))


def test_a_run_logs_one_report_of_counts_without_personal_data() -> None:
    directory = InMemoryDirectoryProvider(users=[_user(1), _user(2, manager_email="user1@example.test")])

    with capture_logs() as logs:
        run_google_import(_scopes(), apply=True, directory=directory)

    (report,) = [log for log in logs if log["event"] == "people_google_import_run"]
    assert (report["created"], report["applied"], report["log_level"]) == (2, True, "info")
    assert isinstance(report["duration_s"], float)
    values = " ".join(str(value) for value in report.values())
    assert "@" not in values and "Person Number" not in values and "10000" not in values


def test_a_tripped_guard_warns_with_counts() -> None:
    scopes = _scopes()
    run_google_import(scopes, apply=True, directory=InMemoryDirectoryProvider(users=[_user(1)]))

    with capture_logs() as logs:
        run_google_import(scopes, apply=True, directory=InMemoryDirectoryProvider(users=[]))

    guard = [log for log in logs if log["event"] == "people_import_deactivation_guard"]
    assert guard and guard[0]["log_level"] == "warning" and guard[0]["would_deactivate"] == 1


def test_a_failed_listing_logs_one_error_and_does_not_raise() -> None:
    failing = InMemoryDirectoryProvider(
        results={"list_users": OperationResult.error(OperationStatus.TRANSIENT_ERROR, "down", error_code="HTTP_ERROR")}
    )

    with capture_logs() as logs:
        run_google_import(_scopes(), apply=True, directory=failing)

    (failed,) = [log for log in logs if log["event"] == "people_google_import_failed"]
    assert (failed["log_level"], failed["error_code"]) == ("error", "HTTP_ERROR")
