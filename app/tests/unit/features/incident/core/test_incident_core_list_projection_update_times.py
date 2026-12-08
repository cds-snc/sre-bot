"""``update_times`` writes the incident's times to F:J of its row, or its full row when it has none keyed.

The Sheets service is a stateful stand-in at the gateway factory; settings are
stubbed at their getters. A row keyed by the incident id in K gets only
F<n>:J<n>, so a status written to D by another change is never overwritten by a
time change's older copy of the incident. A row found through a fallback (the id
in F, or a legacy row's channel link) is rewritten in full, A<n>:K<n>, and no row
is an append. Every write that puts values in F:J also sets that row's number
formats: F to H a date and time, I and J elapsed hours, on the tab id the
spreadsheet reports for Sheet1.
"""

import dataclasses
from datetime import UTC, datetime, timedelta

import pytest

from contracts.operations.status import OperationStatus
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters.google_sheets import GoogleSheetsIncidentListProjection
from features.incident.core.domain import Incident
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

START = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
DATE_TIME = {"type": "DATE_TIME", "pattern": "yyyy-mm-dd hh:mm"}
ELAPSED = {"type": "TIME", "pattern": "[h]:mm"}


def _timed(incident: Incident | None = None) -> Incident:
    return dataclasses.replace(
        incident or listed_incident(),
        impact_started_at=START,
        detected_at=START + timedelta(minutes=45),
        impact_ended_at=START + timedelta(hours=26, minutes=30),
    )


TIMES = ["2026-10-01 09:00", "2026-10-01 09:45", "2026-10-02 11:30", "26:30", "0:45"]


async def test_keyed_row_gets_only_its_time_cells(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only F<n>:J<n> is written, user-entered, on the row keyed by the id in K; nothing is appended."""
    sheet = FakeSheetsService([listed_row(incident_id="id-0"), listed_row()])
    install_sheet(monkeypatch, sheet)

    result = await GoogleSheetsIncidentListProjection().update_times(_timed())

    assert result.status is OperationStatus.SUCCESS
    (batch,) = sheet.sent("batchUpdate")
    assert batch.kwargs == {
        "spreadsheetId": SHEET_ID,
        "body": {"valueInputOption": "USER_ENTERED", "data": [{"range": "Sheet1!F3:J3", "values": [TIMES]}]},
    }
    assert sheet.sent("update") == []
    assert sheet.sent("append") == []
    assert sheet.data_rows() == [listed_row(incident_id="id-0"), [*listed_row()[:5], *TIMES, "id-1"]]


async def test_an_older_copy_of_the_incident_keeps_the_newer_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """A time change whose incident still says In Progress leaves the Closed a status change wrote to D."""
    sheet = FakeSheetsService([listed_row(status="Closed")])
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_times(_timed(listed_incident(status=IncidentStatus.IN_PROGRESS)))

    (row,) = sheet.data_rows()
    assert row[3] == "Closed"
    assert row[5:10] == TIMES


@pytest.mark.parametrize(
    "found",
    [sheet_row("d", "t", "p", "Open", CHANNEL_FORMULA), sheet_row("d", "t", "p", "Open", "c", f="id-1")],
    ids=["by-channel", "by-id-in-f"],
)
async def test_row_found_by_a_fallback_is_rewritten_in_full(monkeypatch: pytest.MonkeyPatch, found: list[str]) -> None:
    """A legacy row, or a row with the id in F, gets the whole row at A<n>:K<n>, keyed in K."""
    sheet = FakeSheetsService([found])
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_times(_timed())

    (update,) = sheet.sent("update")
    assert update.kwargs["range"] == "Sheet1!A2:K2"
    assert sheet.data_rows() == [[*listed_row()[:5], *TIMES, "id-1"]]


async def test_missing_row_is_appended_in_full(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no row the full row is appended once, with no SDK retry."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_times(_timed())

    (append,) = sheet.sent("append")
    assert append.num_retries == 0
    assert sheet.data_rows() == [[*listed_row()[:5], *TIMES, "id-1"]]


@pytest.mark.parametrize(
    "rows",
    [[listed_row()], [sheet_row("d", "t", "p", "Open", "c", f="id-1")], []],
    ids=["keyed", "fallback", "appended"],
)
async def test_the_written_row_gets_date_and_elapsed_formats(monkeypatch: pytest.MonkeyPatch, rows: list[list[str]]) -> None:
    """F-H become yyyy-mm-dd hh:mm and I-J [h]:mm on the written row, so 26:30 is not shown as a time of day."""
    sheet = FakeSheetsService(rows)
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_times(_timed())

    assert [sheet.number_format(2, column) for column in "FGHIJ"] == [DATE_TIME] * 3 + [ELAPSED] * 2
    assert [sheet.number_format(2, column) for column in "ADEK"] == [None] * 4


async def test_formats_target_the_tab_id_the_spreadsheet_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sheet1's tab id is read, not assumed to be 0; the format request names it."""
    sheet = FakeSheetsService([listed_row()])
    sheet.tabs["Sheet1"].sheet_id = 7
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().update_times(_timed())

    (properties,) = sheet.sent("spreadsheets.get")
    assert properties.kwargs == {"spreadsheetId": SHEET_ID, "fields": "sheets.properties(sheetId,title)"}
    (formats,) = sheet.sent("spreadsheets.batchUpdate")
    assert {request["repeatCell"]["range"]["sheetId"] for request in formats.kwargs["body"]["requests"]} == {7}
    assert sheet.number_format(2, "I") == ELAPSED
