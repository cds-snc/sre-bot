"""``rebuild`` rewrites the incident list sheet from the incidents given, keeping every row where it is.

The Sheets service is the stateful stand-in at the gateway factory, holding
Sheet1 and any other tab, and applying a spreadsheet batchUpdate all or nothing
as the API documents. A dry run reads and plans only. An apply writes the
planned rows to a hidden staging tab formatted as Sheet1's rows are, reads them back
cell for cell, then makes one batchUpdate
that pastes the formulas into Sheet1's own rows, formats their times (F-H as
dates and times, I-J as elapsed hours, as the bot writes them), clears
duplicates, dates the appended rows and deletes the staging tab; an apply also
deletes a staging tab an earlier run left. Assertions read Sheet1's rows and the
recorded requests: no failed run changes Sheet1, and neither the staging tab
add nor the swap is ever resent.
"""

import dataclasses
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters import slack
from features.incident.core.adapters.google_sheets import STAGING_TAB, GoogleSheetsIncidentListProjection
from features.incident.core.adapters.list_rows import list_row
from features.incident.core.adapters.slack import slack_conversation_label, slack_conversation_link
from features.incident.core.domain import ConversationReference, Incident
from tests.factories.incident_list_sheet import (
    CHANNEL_FORMULA,
    REPORT_FORMULA,
    FakeSheetsService,
    install_sheet,
    listed_incident,
    sheet_row,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def slack_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Slack tenant the channel links carry, installed before any expected row is built."""
    monkeypatch.setattr(slack, "get_slack_settings", lambda: SimpleNamespace(tenant=SimpleNamespace(team_id="T0SLACK")))


def _row(incident: Incident) -> list[str]:
    conversation = incident.conversation
    return list_row(
        incident,
        channel_link=slack_conversation_link(conversation) if conversation is not None else None,
        channel_label=slack_conversation_label(incident) if conversation is not None else None,
    )


def _sheet(monkeypatch: pytest.MonkeyPatch, rows: Callable[[], list[list[str]]] = list) -> FakeSheetsService:
    """Install an empty sheet, then seed it: rows built after the Slack tenant is installed carry its team in links."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)
    sheet.seed(rows())
    return sheet


async def test_a_dry_run_plans_and_writes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The plan names the stale row and the append; no tab is added and Sheet1 is unchanged."""
    stale = _row(listed_incident("id-1", status=IncidentStatus.OPEN))
    sheet = _sheet(monkeypatch, lambda: [list(stale)])
    incidents = [listed_incident("id-1", status=IncidentStatus.CLOSED), listed_incident("id-2", channel="C2")]

    result = await GoogleSheetsIncidentListProjection().rebuild(incidents, apply=False)

    assert result.is_success and result.data is not None
    assert result.data.changed_cells == (0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0)
    assert result.data.appended == ("id-2",)
    assert sheet.data_rows() == [stale]
    assert sheet.sent("spreadsheets.batchUpdate") == []
    assert [request.kwargs["range"] for request in sheet.sent("get")] == ["Sheet1!A:K"]


async def test_an_apply_rewrites_rows_in_place_and_appends_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    """The stale row is rewritten where it is, the legacy row gains its id, the missing incident is appended."""
    legacy = sheet_row("2026-10-01", REPORT_FORMULA, "Notify", "In Progress", CHANNEL_FORMULA)
    other = _row(listed_incident("id-2", status=IncidentStatus.OPEN, channel="C2"))
    sheet = _sheet(monkeypatch, lambda: [legacy, list(other)])
    incidents = [
        listed_incident("id-1"),
        listed_incident("id-2", status=IncidentStatus.CLOSED, channel="C2"),
        listed_incident("id-3", channel="C3"),
    ]

    result = await GoogleSheetsIncidentListProjection().rebuild(incidents, apply=True)

    assert result.is_success
    assert sheet.data_rows() == [_row(incidents[0]), _row(incidents[1]), _row(incidents[2])]
    assert sheet.tab(STAGING_TAB) is None
    times = {(row, column) for row in (1, 2, 3) for column in range(5, 10)}
    assert sheet.tabs["Sheet1"].formats.keys() == {(3, 0)} | times
    assert sheet.tabs["Sheet1"].formats[(1, 5)]["numberFormat"] == {"type": "DATE_TIME", "pattern": "yyyy-mm-dd hh:mm"}
    assert sheet.tabs["Sheet1"].formats[(1, 8)]["numberFormat"] == {"type": "TIME", "pattern": "[h]:mm"}


async def test_an_apply_moves_an_id_in_f_to_k_and_writes_the_times(monkeypatch: pytest.MonkeyPatch) -> None:
    """A row written while the key was in F is rewritten in place: F holds the impact start, K the id."""
    early = sheet_row("2026-10-01", REPORT_FORMULA, "Notify", "In Progress", CHANNEL_FORMULA, f="id-1")
    sheet = _sheet(monkeypatch, lambda: [early])
    start = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
    incident = dataclasses.replace(listed_incident("id-1"), impact_started_at=start, impact_ended_at=start + timedelta(hours=3))

    result = await GoogleSheetsIncidentListProjection().rebuild([incident], apply=True)

    assert result.data is not None and result.data.found_by_f == 1
    assert sheet.data_rows() == [_row(incident)]
    assert sheet.data_rows()[0][5:] == ["2026-10-01 09:00", "", "2026-10-01 12:00", "3:00", "", "id-1"]


async def test_the_swap_is_one_batch_never_resent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two spreadsheet batchUpdates: the staging tab add, then the swap; both with SDK retries off."""
    sheet = _sheet(monkeypatch, lambda: [_row(listed_incident("id-1", status=IncidentStatus.OPEN))])

    await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    batches = sheet.sent("spreadsheets.batchUpdate")
    assert [request.num_retries for request in batches] == [0, 0]
    added = batches[0].kwargs["body"]["requests"][0]["addSheet"]["properties"]
    assert added["title"] == STAGING_TAB and added["hidden"] is True
    kinds = [next(iter(request)) for request in batches[1].kwargs["body"]["requests"]]
    assert kinds == ["copyPaste", "repeatCell", "repeatCell", "deleteSheet"]


async def test_duplicate_rows_are_cleared_and_stray_rows_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    """A second row for an incident is blanked; a row matching nothing stays as it was."""
    row = _row(listed_incident("id-1"))
    stray = sheet_row("2025-01-01", "Hand-added", "", "Closed", "", key="id-unknown")
    sheet = _sheet(monkeypatch, lambda: [list(row), list(row), stray])

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.data is not None and result.data.unmatched == (4,)
    assert sheet.data_rows() == [row, [""] * 11, stray]


async def test_nothing_to_change_makes_no_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """A sheet already matching the records gets no batchUpdate: a second apply is a no-op."""
    sheet = _sheet(monkeypatch, lambda: [_row(listed_incident("id-1"))])

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.is_success
    assert sheet.sent("spreadsheets.batchUpdate") == []


async def test_a_blocked_plan_is_not_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    """Appending while a row stays unmatched could duplicate an incident: the apply writes nothing."""
    plain = sheet_row("2024-01-01", "Old outage", "Notify", "Closed", "#2024-01-01-old-outage")
    sheet = _sheet(monkeypatch, lambda: [plain])

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-old")], apply=True)

    assert result.is_success and result.data is not None and result.data.blocked
    assert sheet.data_rows() == [plain]
    assert sheet.sent("spreadsheets.batchUpdate") == []


async def test_a_staging_tab_left_by_a_crashed_run_is_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first batch deletes the old staging tab before adding the new one, under a new id."""
    sheet = _sheet(monkeypatch)
    await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=False)
    sheet.tabs[STAGING_TAB] = sheet.tabs["Sheet1"].__class__(sheet_id=7, rows=[["junk"]])

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.is_success
    first = sheet.sent("spreadsheets.batchUpdate")[0].kwargs["body"]["requests"]
    assert first[0] == {"deleteSheet": {"sheetId": 7}}
    assert first[1]["addSheet"]["properties"]["sheetId"] == 8
    assert sheet.data_rows() == [_row(listed_incident("id-1"))]


async def test_a_staging_tab_that_does_not_read_back_stops_before_the_swap(monkeypatch: pytest.MonkeyPatch) -> None:
    """A read-back missing the planned id fails the run, deletes the staging tab and leaves Sheet1 unchanged."""
    stale = _row(listed_incident("id-1", status=IncidentStatus.OPEN))
    sheet = _sheet(monkeypatch, lambda: [list(stale)])
    sheet.staging_read = [[], sheet_row("2026-10-01", "x", "x", "Closed", "x", key="someone-else")]

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INVALID_RESPONSE
    assert sheet.data_rows() == [stale]
    assert sheet.tab(STAGING_TAB) is None


async def test_a_staging_row_differing_in_any_cell_stops_before_the_swap(monkeypatch: pytest.MonkeyPatch) -> None:
    """A read-back with the right id and links but another status fails the run and leaves Sheet1 unchanged."""
    stale = _row(listed_incident("id-1", status=IncidentStatus.OPEN))
    sheet = _sheet(monkeypatch, lambda: [list(stale)])
    altered = _row(listed_incident("id-1"))
    altered[3] = ""
    sheet.staging_read = [[], altered]

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INVALID_RESPONSE
    assert sheet.data_rows() == [stale]
    assert sheet.tab(STAGING_TAB) is None


async def test_the_staging_tab_is_formatted_and_read_back_as_sheet1_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """The add batch formats the staged rows' A, F-H and I-J; the read-back renders formulas and formatted dates."""
    sheet = _sheet(monkeypatch, lambda: [_row(listed_incident("id-1", status=IncidentStatus.OPEN))])

    await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    add = sheet.sent("spreadsheets.batchUpdate")[0].kwargs["body"]["requests"]
    staging = add[0]["addSheet"]["properties"]["sheetId"]
    formats = [
        (request["repeatCell"]["range"], request["repeatCell"]["cell"]["userEnteredFormat"]["numberFormat"])
        for request in add[1:]
    ]
    assert [(grid["sheetId"], grid["startRowIndex"], grid["endRowIndex"]) for grid, _ in formats] == [(staging, 1, 2)] * 3
    assert [(grid["startColumnIndex"], grid["endColumnIndex"], number["type"]) for grid, number in formats] == [
        (0, 1, "DATE"),
        (5, 8, "DATE_TIME"),
        (8, 10, "TIME"),
    ]
    read_back = sheet.sent("get")[-1].kwargs
    assert read_back["range"] == f"'{STAGING_TAB}'!A:K"
    assert (read_back["valueRenderOption"], read_back["dateTimeRenderOption"]) == ("FORMULA", "FORMATTED_STRING")


async def test_a_clearing_apply_deletes_a_leftover_staging_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    """An apply that only clears a duplicate row also deletes the staging tab a crashed run left, in the same swap."""
    row = _row(listed_incident("id-1"))
    sheet = _sheet(monkeypatch, lambda: [list(row), list(row)])
    sheet.tabs[STAGING_TAB] = sheet.tabs["Sheet1"].__class__(sheet_id=7, rows=[["stale"]])

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.is_success
    assert sheet.data_rows() == [row, [""] * 11]
    assert sheet.tab(STAGING_TAB) is None
    assert len(sheet.sent("spreadsheets.batchUpdate")) == 1


async def test_an_apply_with_nothing_to_change_deletes_a_leftover_staging_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    """A sheet already matching the records still loses a staging tab a crashed run left; its rows are unchanged."""
    row = _row(listed_incident("id-1"))
    sheet = _sheet(monkeypatch, lambda: [list(row)])
    sheet.tabs[STAGING_TAB] = sheet.tabs["Sheet1"].__class__(sheet_id=7, rows=[["stale"]])

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.is_success
    assert sheet.data_rows() == [row]
    assert sheet.tab(STAGING_TAB) is None
    swap = sheet.sent("spreadsheets.batchUpdate")
    assert [batch.kwargs["body"]["requests"] for batch in swap] == [[{"deleteSheet": {"sheetId": 7}}]]


async def test_a_dry_run_leaves_a_leftover_staging_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dry run writes nothing, a leftover staging tab included."""
    sheet = _sheet(monkeypatch, lambda: [_row(listed_incident("id-1"))])
    sheet.tabs[STAGING_TAB] = sheet.tabs["Sheet1"].__class__(sheet_id=7, rows=[["stale"]])

    await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=False)

    assert sheet.tab(STAGING_TAB) is not None
    assert sheet.sent("spreadsheets.batchUpdate") == []


async def test_a_failed_swap_leaves_sheet1_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    """The swap batch fails as a whole: Sheet1 keeps its rows and the staging tab is removed."""
    stale = _row(listed_incident("id-1", status=IncidentStatus.OPEN))
    sheet = _sheet(monkeypatch, lambda: [list(stale)])
    sheet.fail_on = "copyPaste"

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert sheet.data_rows() == [stale]
    assert sheet.tab(STAGING_TAB) is None


async def test_appends_beyond_the_grid_extend_it_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """When the appended rows pass Sheet1's row count, the swap appends grid rows before pasting."""
    sheet = _sheet(monkeypatch)
    sheet.tabs["Sheet1"].row_count = 1

    result = await GoogleSheetsIncidentListProjection().rebuild(
        [listed_incident("id-1"), listed_incident("id-2", channel="C2")], apply=True
    )

    assert result.is_success
    swap = sheet.sent("spreadsheets.batchUpdate")[1].kwargs["body"]["requests"]
    assert swap[0] == {"appendDimension": {"sheetId": 0, "dimension": "ROWS", "length": 2}}
    assert len(sheet.data_rows()) == 2


async def test_a_missing_sheet1_tab_is_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """A spreadsheet without Sheet1 is NOT_FOUND with RANGE_NOT_FOUND, before any read of rows."""
    sheet = _sheet(monkeypatch)
    sheet.tabs = {"Other": sheet.tabs.pop("Sheet1")}

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.status is OperationStatus.NOT_FOUND
    assert result.error_code == ErrorCode.RANGE_NOT_FOUND
    assert sheet.sent("get") == []


async def test_missing_settings_refuse_before_any_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """No sheet id is CONFIG_NOT_CONFIGURED and nothing is sent."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet, sheet_id="")

    result = await GoogleSheetsIncidentListProjection().rebuild([listed_incident("id-1")], apply=True)

    assert result.error_code == ErrorCode.CONFIG_NOT_CONFIGURED
    assert sheet.requests == []


async def test_a_conversation_on_another_system_is_unsupported(monkeypatch: pytest.MonkeyPatch) -> None:
    """The list links Slack channels only; the caller filters others out first."""
    sheet = _sheet(monkeypatch)
    elsewhere = ConversationReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="space-1")

    result = await GoogleSheetsIncidentListProjection().rebuild(
        [dataclasses.replace(listed_incident("id-1"), conversation=elsewhere)], apply=False
    )

    assert result.error_code == ErrorCode.UNSUPPORTED_OPERATION
    assert sheet.requests == []
