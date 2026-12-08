"""``update_status`` sets the Status cell of the incident's row, or writes the full row when there is none.

The Sheets service is a stateful stand-in at the gateway factory. A row keyed by
the incident id in K gets only D<n>. A row found through a fallback (the id in F,
written before the key moved to K, or a legacy row's channel link) is rewritten
in full, A<n>:K<n>, so the id moves to K and F to J come from the record. With no
row the full row is appended carrying the given status. The status is the
argument, not the incident's own. A status-only write sets no number format; a
full-row write formats F to J as the other writes do.
"""

import threading

import pytest

from contracts.operations.status import OperationStatus
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters.google_sheets import GoogleSheetsIncidentListProjection
from tests.factories.incident_list_sheet import (
    CHANNEL_FORMULA,
    SHEET_ID,
    FakeSheetsService,
    install_sheet,
    listed_incident,
    listed_row,
    sheet_row,
)

pytestmark = pytest.mark.unit


async def test_row_found_by_id_gets_only_its_status_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only D<n> is written, user-entered, on the row keyed by the id in K."""
    sheet = FakeSheetsService(
        [sheet_row("d", "t", "p", "In Progress", "c", key="other"), sheet_row("d", "t", "p", "In Progress", "c", key="id-1")]
    )
    install_sheet(monkeypatch, sheet)

    result = await GoogleSheetsIncidentListProjection().update_status(listed_incident(), IncidentStatus.CLOSED)

    assert result.status is OperationStatus.SUCCESS
    (batch,) = sheet.sent("batchUpdate")
    assert batch.kwargs == {
        "spreadsheetId": SHEET_ID,
        "body": {"valueInputOption": "USER_ENTERED", "data": [{"range": "Sheet1!D3", "values": [["Closed"]]}]},
    }
    assert sheet.data_rows()[0][3] == "In Progress"
    assert sheet.data_rows()[1] == sheet_row("d", "t", "p", "Closed", "c", key="id-1")
    assert sheet.sent("append") == []


@pytest.mark.parametrize(
    "found",
    [sheet_row("d", "t", "p", "In Progress", CHANNEL_FORMULA), sheet_row("d", "t", "p", "In Progress", "c", f="id-1")],
    ids=["by-channel", "by-id-in-f"],
)
async def test_row_found_by_a_fallback_is_rewritten_in_full(monkeypatch: pytest.MonkeyPatch, found: list[str]) -> None:
    """A legacy row, or a row with the id in F, gets the whole row: the status, empty F to J and the id in K."""
    sheet = FakeSheetsService([found])
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_status(listed_incident(), IncidentStatus.CLOSED)

    (update,) = sheet.sent("update")
    assert update.kwargs["range"] == "Sheet1!A2:K2"
    assert sheet.sent("batchUpdate") == []
    assert sheet.data_rows() == [listed_row("Closed")]


async def test_missing_row_is_appended_in_full_with_the_given_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no row for the incident the whole row is written, carrying the status asked for."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)

    result = await GoogleSheetsIncidentListProjection().update_status(listed_incident(), IncidentStatus.REVIEWED)

    assert result.status is OperationStatus.SUCCESS
    (append,) = sheet.sent("append")
    assert append.num_retries == 0
    assert sheet.data_rows() == [listed_row("Reviewed")]


async def test_lookup_and_write_share_one_thread_off_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """One thread hop per call, never the event loop's thread; the lookup reads E:K as formulas."""
    sheet = FakeSheetsService([sheet_row("d", "t", "p", "Open", "c", key="id-1")])
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_status(listed_incident(), IncidentStatus.CLOSED)

    (get,) = sheet.sent("get")
    assert get.kwargs["range"] == "Sheet1!E:K"
    assert get.kwargs["valueRenderOption"] == "FORMULA"
    threads = {request.thread for request in sheet.requests}
    assert len(threads) == 1
    assert threads != {threading.get_ident()}


async def test_a_status_cell_write_sets_no_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """Writing D alone reads no tab properties and sends no format request."""
    sheet = FakeSheetsService([listed_row()])
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_status(listed_incident(), IncidentStatus.CLOSED)

    assert sheet.sent("spreadsheets.get") == []
    assert sheet.sent("spreadsheets.batchUpdate") == []


async def test_a_full_row_write_formats_the_time_cells(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no row, the appended row's I and J get the elapsed-hours format."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_status(listed_incident(), IncidentStatus.CLOSED)

    assert sheet.number_format(2, "I") == {"type": "TIME", "pattern": "[h]:mm"}
