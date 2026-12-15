"""Unit tests for the webhook instance upgrade job: one run over the records, its report, and its registration.

Records live in the in-memory store and the tenant verifier is a fake; a subclass of the store acts
as a concurrent writer or a failing backend. Assertions are on the stored records, the report event
and what reaches the job registry. Captured logs are checked for the URL token and other identifiers.
"""

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
import structlog

from capabilities.webhooks import plugin
from capabilities.webhooks.entrypoints.instance_upgrade_job import InstanceUpgradeRunner, run_instance_upgrade
from capabilities.webhooks.settings import get_webhooks_settings
from capabilities.webhooks.store import instances_table
from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from contracts.records import ExpectedValue, RecordChange, RecordStore, RecordTable
from contracts.services import ServiceScopeOpener
from contracts.workplace import TenantVerifier, WorkplaceSystem
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.services import FakeServiceScopeOpener
from tests.factories.tenant_verifier import FakeTenantVerifier

pytestmark = pytest.mark.unit

TABLE = instances_table("webhooks")
TENANT = "T-SLACK"
SECRETS = ("token-", "C-CHANNEL", "U-CREATOR")


class _Records(InMemoryRecordStore):
    """Counts the updates, and can act first or fail."""

    def __init__(self) -> None:
        super().__init__()
        self.updates = 0
        self.before_update: Callable[[dict[str, Any]], None] | None = None
        self.update_failure: OperationResult | None = None
        self.read_result: OperationResult | None = None

    def update(
        self,
        table: RecordTable,
        key: dict[str, Any],
        changes: Sequence[RecordChange],
        *,
        expected: Mapping[str, ExpectedValue] | None = None,
    ) -> OperationResult:
        self.updates += 1
        if self.before_update is not None:
            self.before_update(key)
        if self.update_failure is not None:
            return self.update_failure
        return super().update(table, key, changes, expected=expected)

    def read_all(self, table: RecordTable, *, max_items: int) -> OperationResult:
        if self.read_result is not None:
            return self.read_result
        return super().read_all(table, max_items=max_items)


def _item(number: int, **overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": f"token-{number}",
        "channel": f"C-CHANNEL-{number}",
        "name": f"hook {number}",
        "created_at": f"2026-01-0{number} 00:00:00",
        "active": True,
        "user_id": "U-CREATOR",
        "hook_type": "alert",
    }
    item.update(overrides)
    return {name: value for name, value in item.items() if value is not None}


def _seeded(*items: dict[str, Any]) -> _Records:
    records = _Records()
    for item in items:
        assert records.put(TABLE, item).is_success
    return records


def _verifier(result: OperationResult[str] | None = None) -> FakeTenantVerifier:
    return FakeTenantVerifier({WorkplaceSystem.SLACK: OperationResult.success(data=TENANT) if result is None else result})


def _runner(records: _Records, *, verifier: FakeTenantVerifier | None = None, max_items: int = 100) -> InstanceUpgradeRunner:
    return InstanceUpgradeRunner(records, TABLE, _verifier() if verifier is None else verifier, max_items)


def _stored(records: _Records) -> list[dict[str, Any]]:
    result = records.read_all(TABLE, max_items=100)
    return sorted(result.data, key=lambda item: item["id"])


def test_apply_upgrades_every_record_and_a_rerun_writes_nothing() -> None:
    records = _seeded(_item(1), _item(2, hook_type="info"), _item(3, active=False))

    first = _runner(records).run(apply=True)
    after_first = _stored(records)
    updates = records.updates
    second = _runner(records).run(apply=True)

    assert (first.outcome, first.scanned, first.to_upgrade, first.upgraded, first.pending) == ("succeeded", 3, 3, 3, 0)
    assert (second.already_upgraded, second.to_upgrade, second.upgraded) == (3, 0, 0)
    assert records.updates == updates
    assert _stored(records) == after_first
    assert len({item["instance_ref"] for item in after_first}) == 3
    assert [item["destinations"][0]["triage"] for item in after_first] == [True, False, True]


def test_apply_keeps_every_legacy_attribute_as_it_was() -> None:
    before = _item(1)
    records = _seeded(before)

    _runner(records).run(apply=True)

    (stored,) = _stored(records)
    assert {name: stored[name] for name in before} == before


def test_a_dry_run_reports_the_work_and_writes_nothing() -> None:
    records = _seeded(_item(1), _item(2))

    report = _runner(records).run(apply=False)

    assert (report.mode, report.outcome, report.to_upgrade, report.upgraded, report.pending) == ("dry_run", "succeeded", 2, 0, 2)
    assert records.updates == 0


@pytest.mark.parametrize("apply", [True, False])
def test_one_unreadable_record_fails_the_run_before_any_write(apply: bool) -> None:
    records = _seeded(_item(1), _item(2, channel=None))

    report = _runner(records).run(apply=apply)

    assert (report.outcome, report.failures) == ("failed", ("unreadable_records",))
    assert report.unreadable == (("2026-01-02 00:00:00", "channel"),)
    assert records.updates == 0


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(OperationResult.permanent_error("another tenant", ErrorCode.TENANT_MISMATCH), id="mismatch"),
        pytest.param(OperationResult.transient_error("no answer", ErrorCode.TENANT_CHECK_FAILED), id="check-failed"),
    ],
)
def test_an_unverified_tenant_fails_the_run_before_any_write(result: OperationResult[str]) -> None:
    records = _seeded(_item(1))

    report = _runner(records, verifier=_verifier(result)).run(apply=True)

    assert report.failures == ("tenant_check_failed",)
    assert records.updates == 0


def test_a_table_past_the_cap_fails_the_run_and_names_the_cap() -> None:
    records = _seeded(_item(1), _item(2))

    report = _runner(records, max_items=1).run(apply=True)

    assert (report.failures, report.cap) == (("read_limit_exceeded",), 1)
    assert records.updates == 0


def test_a_failed_read_fails_the_run() -> None:
    records = _seeded(_item(1))
    records.read_result = OperationResult.transient_error("store down", "THROTTLED")

    assert _runner(records).run(apply=True).failures == ("read_failed",)


def test_a_record_without_a_key_is_reported_and_blocks_the_run() -> None:
    records = _seeded()
    records.read_result = OperationResult.success(data=[_item(1), _item(2, id=None)])

    report = _runner(records).run(apply=True)

    assert (report.failures, report.unreadable) == (("unreadable_records",), (("2026-01-02 00:00:00", "id"),))
    assert records.updates == 0


def test_the_report_withholds_an_identifier_stored_as_the_creation_time() -> None:
    with structlog.testing.capture_logs() as logs:
        _runner(_seeded(_item(1, created_at="C-CHANNEL-1", name=None))).run(apply=True)

    (report,) = [entry for entry in logs if entry["event"] == "webhook_instance_upgrade_report"]
    assert report["unreadable"] == (("unknown", "name"),)
    assert not any(secret in repr(logs) for secret in SECRETS)


def test_an_empty_table_has_nothing_to_do() -> None:
    report = _runner(_seeded()).run(apply=True)

    assert (report.outcome, report.scanned, report.pending) == ("succeeded", 0, 0)


def test_a_record_changed_since_the_read_is_left_for_the_next_run() -> None:
    records = _seeded(_item(1))

    def change(key: dict[str, Any]) -> None:
        records.before_update = None
        InMemoryRecordStore.put(records, TABLE, _item(1, channel="C-CHANNEL-NEW"))

    records.before_update = change

    first = _runner(records).run(apply=True)
    second = _runner(records).run(apply=True)

    assert (first.guard_lost, first.upgraded, first.pending) == (1, 0, 1)
    assert (second.upgraded, second.pending) == (1, 0)
    assert _stored(records)[0]["destinations"][0]["conversation_id"] == "C-CHANNEL-NEW"


def test_a_record_deleted_since_the_read_is_not_created() -> None:
    records = _seeded(_item(1))
    records.before_update = lambda key: records.delete(TABLE, key) and None

    report = _runner(records).run(apply=True)

    assert (report.guard_lost, report.upgraded) == (1, 0)
    assert _stored(records) == []


def test_a_failed_write_stops_the_run_and_the_rest_stays_pending() -> None:
    records = _seeded(_item(1), _item(2))
    records.update_failure = OperationResult.transient_error("throttled", "THROTTLED")

    report = _runner(records).run(apply=True)

    assert (report.failures, report.upgraded, report.pending) == (("write_failed",), 0, 2)
    assert records.updates == 1


@pytest.mark.parametrize(
    "items",
    [
        pytest.param((_item(1), _item(2)), id="clean"),
        pytest.param((_item(1), _item(2, name=None)), id="unreadable"),
    ],
)
def test_the_report_event_holds_no_token_channel_or_user(items: tuple[dict[str, Any], ...]) -> None:
    with structlog.testing.capture_logs() as logs:
        _runner(_seeded(*items)).run(apply=True)

    reports = [entry for entry in logs if entry["event"] == "webhook_instance_upgrade_report"]
    assert len(reports) == 1
    assert not any(secret in repr(logs) for secret in SECRETS)


def test_a_failed_run_is_reported_as_an_error() -> None:
    with structlog.testing.capture_logs() as logs:
        _runner(_seeded(_item(1, name=None))).run(apply=True)

    assert [entry["log_level"] for entry in logs if entry["event"] == "webhook_instance_upgrade_report"] == ["error"]


def test_a_run_resolves_its_services_in_one_scope() -> None:
    records = _seeded(_item(1))
    scopes = FakeServiceScopeOpener(
        {
            RecordStore: records,
            TenantVerifier: _verifier(),
        }
    )

    run_instance_upgrade(scopes, apply=True)

    assert (scopes.opened, scopes.closed) == (1, 1)
    assert _stored(records)[0]["record_version"] == 1


@dataclass(frozen=True)
class _Registration:
    job_name: str
    every: timedelta
    lease_ttl: timedelta | None
    run_at_start: bool = False


class _Registry:
    def __init__(self) -> None:
        self.registrations: list[_Registration] = []
        self._scopes = FakeServiceScopeOpener({})

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return self._scopes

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
        self.registrations.append(_Registration(job_name, every, lease_ttl, run_at_start))


@pytest.fixture
def _clear_settings() -> Iterator[None]:
    get_webhooks_settings.cache_clear()
    yield
    get_webhooks_settings.cache_clear()


def test_the_default_mode_registers_nothing() -> None:
    registry = _Registry()

    plugin.register_background_jobs(registry)

    assert registry.registrations == []


@pytest.mark.parametrize("mode", ["dry_run", "apply"])
def test_a_run_mode_registers_one_leased_interval_job(monkeypatch: pytest.MonkeyPatch, _clear_settings: None, mode: str) -> None:
    """Leased, and without a run at start: its first run stays one interval after registration."""
    monkeypatch.setenv("WEBHOOKS__UPGRADE_MODE", mode)
    registry = _Registry()

    plugin.register_background_jobs(registry)

    assert registry.registrations == [_Registration("webhooks_instance_upgrade", timedelta(minutes=30), timedelta(seconds=900))]


def test_an_unknown_mode_is_refused(monkeypatch: pytest.MonkeyPatch, _clear_settings: None) -> None:
    monkeypatch.setenv("WEBHOOKS__UPGRADE_MODE", "sometimes")

    with pytest.raises(Exception, match="upgrade_mode"):
        get_webhooks_settings()
