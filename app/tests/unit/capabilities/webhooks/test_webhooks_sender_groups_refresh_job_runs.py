"""Unit tests for the sender-groups refresh job: what one run keeps, drops and logs, and when it is registered.

The organisation is the cloud accounts capability's in-memory source, a seeded tree or a scripted failure;
the clock is the test's. Assertions are on the effective list callers would read and on the one outcome
line a run logs, which is checked for account and group ids. The group ids are env-only, so they reach
the slice from the environment while the files carry the other keys.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.cloud_accounts.adapters.in_memory import InMemoryCloudAccounts
from capabilities.cloud_accounts.api import CloudAccounts, MemberAccount
from capabilities.webhooks import plugin
from capabilities.webhooks.entrypoints.sender_groups_job import refresh_sender_groups
from capabilities.webhooks.service import SenderAccounts, SenderSnapshots
from capabilities.webhooks.settings import get_webhooks_settings
from contracts.operations import OperationResult, OperationStatus
from contracts.services import ServiceScopeOpener
from tests.factories.services import FakeServiceScopeOpener
from tests.unit.capabilities.webhooks.conftest import install_webhooks_files

pytestmark = pytest.mark.unit

CONFIGURED = "1" * 12
MEMBER = "2" * 12
SANDBOX = "3" * 12
SUSPENDED = "4" * 12
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
MAX_AGE = timedelta(minutes=60)
TIMINGS = "sns_sender_groups_refresh_minutes = 5\nsns_sender_groups_max_age_minutes = 60\n"


@pytest.fixture(autouse=True)
def _groups_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBHOOKS__SNS_SENDER_ACCOUNT_GROUPS", '["group-root"]')
    monkeypatch.setenv("WEBHOOKS__SNS_SENDER_EXCLUDED_ACCOUNT_GROUPS", '["group-sandbox"]')
    install_webhooks_files(tmp_path, base=f'[webhooks]\nsns_sender_accounts = ["{CONFIGURED}"]\n{TIMINGS}')


def _organisation() -> InMemoryCloudAccounts:
    return InMemoryCloudAccounts(
        children={"group-root": ["group-sandbox"]},
        members={
            "group-root": [MemberAccount(MEMBER, active=True), MemberAccount(SUSPENDED, active=False)],
            "group-sandbox": [MemberAccount(SANDBOX, active=True)],
        },
    )


def _failing(status: OperationStatus = OperationStatus.TRANSIENT_ERROR, code: str = "TimeoutError") -> InMemoryCloudAccounts:
    return InMemoryCloudAccounts(result=OperationResult.error(status, "AWS Organizations: read failed", code))


def _refresh(source: CloudAccounts, snapshots: SenderSnapshots, now: datetime = NOW) -> dict[str, Any]:
    with capture_logs() as logs:
        refresh_sender_groups(source, snapshots, get_webhooks_settings(), clock=lambda: now)
    [line] = logs
    assert line["event"] == "webhook_sns_sender_groups_refresh"
    for identifier in (CONFIGURED, MEMBER, SANDBOX, SUSPENDED, "group-root", "group-sandbox"):
        assert identifier not in repr(line)
    return {key: line.get(key) for key in ("log_level", "outcome", "account_count", "error_code")}


def _accounts(snapshots: SenderSnapshots, now: datetime = NOW) -> frozenset[str]:
    return SenderAccounts(get_webhooks_settings(), snapshots, clock=lambda: now).current().accounts


def test_a_refresh_adds_active_accounts_and_leaves_the_excluded_group_out() -> None:
    source, snapshots = _organisation(), SenderSnapshots()

    line = _refresh(source, snapshots)

    assert _accounts(snapshots) == {CONFIGURED, MEMBER}
    assert source.reads == [(("group-root",), ("group-sandbox",))]
    assert line == {"log_level": "info", "outcome": "ok", "account_count": 1, "error_code": None}


def test_a_refresh_replaces_the_previous_snapshot() -> None:
    """An account that left the organisation leaves the effective list at the next good read."""
    snapshots = SenderSnapshots()
    _refresh(_organisation(), snapshots)

    _refresh(InMemoryCloudAccounts(), snapshots)

    assert _accounts(snapshots) == {CONFIGURED}


@pytest.mark.parametrize(
    ("status", "outcome"),
    [
        (OperationStatus.UNAUTHORIZED, "unauthorized"),
        (OperationStatus.TRANSIENT_ERROR, "failed"),
        (OperationStatus.PERMANENT_ERROR, "failed"),
    ],
)
def test_a_failed_refresh_keeps_the_last_good_snapshot(status: OperationStatus, outcome: str) -> None:
    snapshots = SenderSnapshots()
    _refresh(_organisation(), snapshots)

    line = _refresh(_failing(status, "SomeCode"), snapshots, NOW + timedelta(minutes=5))

    assert _accounts(snapshots, NOW + timedelta(minutes=5)) == {CONFIGURED, MEMBER}
    assert line == {"log_level": "warning", "outcome": outcome, "account_count": 1, "error_code": "SomeCode"}


def test_a_failure_past_the_maximum_age_drops_the_snapshot_once() -> None:
    """A failed read does not renew the age; the drop is one ``stale`` line, later failures are ``failed``."""
    snapshots = SenderSnapshots()
    _refresh(_organisation(), snapshots)
    _refresh(_failing(), snapshots, NOW + MAX_AGE)
    late = NOW + MAX_AGE + timedelta(minutes=5)

    dropped = _refresh(_failing(), snapshots, late)
    later = _refresh(_failing(), snapshots, late + timedelta(minutes=5))

    assert _accounts(snapshots, late) == {CONFIGURED}
    assert dropped == {"log_level": "warning", "outcome": "stale", "account_count": 0, "error_code": "TimeoutError"}
    assert later["outcome"] == "failed"


def test_an_unavailable_source_leaves_the_configured_list_alone() -> None:
    snapshots = SenderSnapshots()

    line = _refresh(InMemoryCloudAccounts(available=False), snapshots)

    assert _accounts(snapshots) == {CONFIGURED}
    assert line == {
        "log_level": "warning",
        "outcome": "failed",
        "account_count": 0,
        "error_code": "CLOUD_ACCOUNTS_UNAVAILABLE",
    }


class _Registry:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, timedelta, timedelta | None]] = []
        self.started: list[str] = []

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return FakeServiceScopeOpener({})

    def register_daily(
        self, *, job_name: str, schedule: str, job: Callable[[], None], lease_ttl: timedelta | None = None
    ) -> None:
        raise AssertionError(f"unexpected daily job {job_name}")

    def register_interval(
        self,
        *,
        job_name: str,
        every: timedelta,
        job: Callable[[], None],
        lease_ttl: timedelta | None = None,
        run_at_start: bool = False,
    ) -> None:
        self.jobs.append((job_name, every, lease_ttl))
        if run_at_start:
            self.started.append(job_name)


def test_a_listed_group_registers_the_refresh_on_every_replica() -> None:
    """No lease: each replica keeps its own snapshot, so each one runs the job."""
    registry = _Registry()

    plugin.register_background_jobs(registry)

    assert registry.jobs == [("webhooks_sender_groups_refresh", timedelta(minutes=5), None)]


def test_the_refresh_runs_once_at_start_so_a_new_replica_reads_the_organisation_at_once() -> None:
    """The registration asks for a run at start; without it the floor would use the configured list alone for one interval."""
    registry = _Registry()

    plugin.register_background_jobs(registry)

    assert registry.started == ["webhooks_sender_groups_refresh"]


def test_no_listed_group_registers_no_refresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEBHOOKS__SNS_SENDER_ACCOUNT_GROUPS")
    install_webhooks_files(tmp_path, base="[webhooks]\n")
    registry = _Registry()

    plugin.register_background_jobs(registry)

    assert registry.jobs == []
