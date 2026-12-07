"""One run of the incident list rebuild service over stored items.

The incidents are read by the real incident store over an in-memory record
store seeded with end-state and legacy items (the upgrade's factories), or by the
fake store where a failure is staged; the sheet is the in-memory list projection,
which plans with the Sheets adapter's planning function. Assertions read the
rows the projection holds, the report, and the one structured report event the
run logs: a dry run writes nothing, an apply writes the plan in declared order,
an unreadable item is skipped and its row left as it is, and the read cap, a
failed sheet call and the append guard each fail the run without a write.
"""

from types import SimpleNamespace

import pytest
from structlog.testing import capture_logs

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from features.incident.core.adapters import slack
from features.incident.core.adapters.in_memory import InMemoryIncidentListProjection
from features.incident.response.service.list_rebuild import ListRebuildPorts, rebuild_incident_list
from tests.factories.incident import record_incident_store
from tests.factories.legacy_upgrade import TABLE, TENANTS, end_state_item, legacy_item, records_with

pytestmark = pytest.mark.unit

_PLAIN = ["2024-01-01", "Old outage", "Notify", "Closed", "#2024-01-01-old-outage", ""]


@pytest.fixture(autouse=True)
def slack_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Slack tenant the channel links carry."""
    monkeypatch.setattr(slack, "get_slack_settings", lambda: SimpleNamespace(tenant=SimpleNamespace(team_id="T0SLACK")))


def _ports(sheet: InMemoryIncidentListProjection, *items: dict[str, object]) -> ListRebuildPorts:
    return ListRebuildPorts(incidents=record_incident_store(records_with(*items), tenants=TENANTS, table=TABLE), sheet=sheet)


async def test_a_dry_run_reports_and_writes_nothing() -> None:
    """Every incident would be appended; the sheet stays empty and the report names them."""
    sheet = InMemoryIncidentListProjection()

    with capture_logs() as logs:
        report = await rebuild_incident_list(
            _ports(sheet, end_state_item("inc-a"), legacy_item("inc-b")), apply=False, max_items=100
        )

    assert report.outcome == "succeeded"
    assert report.plan is not None and set(report.plan.appended) == {"inc-a", "inc-b"}
    assert sheet.rows == []
    (event,) = [log for log in logs if log["event"] == "incident_list_rebuild_report"]
    assert (event["mode"], event["scanned"], event["log_level"]) == ("dry_run", 2, "info")


async def test_an_apply_writes_every_incident_in_declared_order() -> None:
    """End-state and legacy items both get their row, oldest declared first."""
    sheet = InMemoryIncidentListProjection()
    ports = _ports(
        sheet,
        end_state_item("inc-late", declared_at="2026-10-20T00:00:00+00:00"),
        legacy_item("inc-early", created_at="1700000000.0"),
    )

    report = await rebuild_incident_list(ports, apply=True, max_items=100)

    assert report.outcome == "succeeded"
    assert [row[10] for row in sheet.rows] == ["inc-early", "inc-late"]


async def test_an_unreadable_item_is_skipped_and_its_row_kept() -> None:
    """A legacy item the store cannot read is counted; its keyed row is neither rewritten nor unmatched."""
    kept = ["2024-01-01", "Old", "", "Weird", "", "", "", "", "", "", "inc-bad"]
    sheet = InMemoryIncidentListProjection()
    sheet.rows = [list(kept)]

    report = await rebuild_incident_list(
        _ports(sheet, legacy_item("inc-bad", status="Weird"), end_state_item("inc-a")), apply=True, max_items=100
    )

    assert report.outcome == "succeeded"
    assert report.skipped == ("inc-bad",)
    assert sheet.rows[0] == kept
    assert [row[10] for row in sheet.rows] == ["inc-bad", "inc-a"]


async def test_the_read_cap_fails_the_run_before_the_sheet() -> None:
    """More items than the cap: no plan, no write, failure read_limit_exceeded, logged at error."""
    sheet = InMemoryIncidentListProjection()

    with capture_logs() as logs:
        report = await rebuild_incident_list(
            _ports(sheet, end_state_item("inc-a"), end_state_item("inc-b")), apply=True, max_items=1
        )

    assert report.failures == ("read_limit_exceeded",)
    assert report.plan is None and sheet.rows == []
    (event,) = [log for log in logs if log["event"] == "incident_list_rebuild_report"]
    assert event["log_level"] == "error"


async def test_a_failed_sheet_call_fails_the_run() -> None:
    """The sheet's classified failure is reported with its code."""
    failure: OperationResult[None] = OperationResult.error(
        status=OperationStatus.TRANSIENT_ERROR, message="boom", error_code=ErrorCode.RATE_LIMITED
    )
    sheet = InMemoryIncidentListProjection(fail_with=failure)

    report = await rebuild_incident_list(_ports(sheet, end_state_item("inc-a")), apply=True, max_items=100)

    assert report.failures == ("sheet_failed",)
    assert report.error_code == ErrorCode.RATE_LIMITED


async def test_appending_while_rows_stay_unmatched_fails_the_apply() -> None:
    """A row nothing keys and an incident to append: the apply writes nothing and fails with the guard."""
    sheet = InMemoryIncidentListProjection()
    sheet.rows = [list(_PLAIN)]

    report = await rebuild_incident_list(_ports(sheet, end_state_item("inc-a")), apply=True, max_items=100)

    assert report.failures == ("unmatched_rows_with_appends",)
    assert sheet.rows == [_PLAIN]


async def test_a_dry_run_shows_the_guard_without_failing() -> None:
    """The same sheet in a dry run reports the plan as blocked, so it is seen before an apply."""
    sheet = InMemoryIncidentListProjection()
    sheet.rows = [list(_PLAIN)]

    with capture_logs() as logs:
        report = await rebuild_incident_list(_ports(sheet, end_state_item("inc-a")), apply=False, max_items=100)

    assert report.outcome == "succeeded"
    (event,) = [log for log in logs if log["event"] == "incident_list_rebuild_report"]
    assert (event["blocked"], event["unmatched_rows"]) == (True, [2])
