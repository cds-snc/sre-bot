"""``append_row`` upserts the incident's full row on the list sheet.

The Sheets service is a stateful stand-in at the gateway factory; settings are
stubbed at their getters. The incident's row is looked up on E:K with formulas
rendered as typed: found (by K, the id in F or the channel), it is rewritten in
place (A:K, retryable because it is idempotent); not found, it is appended with ``INSERT_ROWS`` and no SDK retry,
since an append has no idempotency key. The written row's F to H are then
formatted as a date and time and I to J as elapsed hours. An incident missing
its report, conversation or product is written with blank or plain cells.
"""

import dataclasses
import threading
from datetime import UTC, datetime, timedelta

import pytest

from contracts.operations.status import OperationStatus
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

ROW = listed_row()


async def test_missing_row_is_appended_with_the_pinned_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """No row for the id: one append at A:A, user-entered so formulas evaluate, rows inserted, no SDK retry."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)

    result = await GoogleSheetsIncidentListProjection().append_row(listed_incident())

    assert result.status is OperationStatus.SUCCESS
    (append,) = sheet.sent("append")
    assert append.kwargs == {
        "spreadsheetId": SHEET_ID,
        "range": "Sheet1!A:A",
        "valueInputOption": "USER_ENTERED",
        "insertDataOption": "INSERT_ROWS",
        "body": {"values": [ROW]},
    }
    assert append.num_retries == 0
    assert sheet.data_rows() == [ROW]


async def test_lookup_reads_columns_e_to_k_as_formulas(monkeypatch: pytest.MonkeyPatch) -> None:
    """The row is located on E:K with the formulas as typed, never the rendered values."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().append_row(listed_incident())

    (get,) = sheet.sent("get")
    assert get.kwargs == {"spreadsheetId": SHEET_ID, "range": "Sheet1!E:K", "valueRenderOption": "FORMULA"}
    assert get.num_retries is None


async def test_existing_row_is_rewritten_in_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """A row keyed by the id in K is updated at A<n>:K<n>, nothing appended, other rows untouched."""
    other = sheet_row("2026-09-01", "x", "", "Closed", "", key="id-0")
    sheet = FakeSheetsService([other, sheet_row("old", "old", "old", "Open", "old", key="id-1")])
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().append_row(listed_incident())

    (update,) = sheet.sent("update")
    assert update.kwargs["range"] == "Sheet1!A3:K3"
    assert update.kwargs["valueInputOption"] == "USER_ENTERED"
    assert update.num_retries is None
    assert sheet.sent("append") == []
    assert sheet.data_rows() == [other, ROW]


async def test_legacy_row_without_id_is_rewritten_and_keyed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A legacy row of the same channel is found by its link and rewritten with the id in K."""
    sheet = FakeSheetsService([sheet_row("2026-10-01", "x", "", "Open", CHANNEL_FORMULA)])
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().append_row(listed_incident())

    assert sheet.data_rows() == [ROW]


async def test_incident_without_conversation_or_report_is_written_not_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without report, conversation and product the row has the plain title and blank cells."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)

    result = await GoogleSheetsIncidentListProjection().append_row(listed_incident(report=False, channel=None, product=None))

    assert result.status is OperationStatus.SUCCESS
    assert sheet.data_rows() == [["2026-10-01", "Database outage", "", "In Progress", "", "", "", "", "", "", "id-1"]]


async def test_row_with_the_id_in_f_moves_the_id_to_k(monkeypatch: pytest.MonkeyPatch) -> None:
    """A row written before the key moved to K is found by the id in F and rewritten: F empty, K the id."""
    sheet = FakeSheetsService([sheet_row("2026-10-01", "x", "", "Open", CHANNEL_FORMULA, f="id-1")])
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().append_row(listed_incident())

    assert sheet.sent("append") == []
    assert sheet.data_rows() == [ROW]


async def test_times_are_written_to_f_through_j(monkeypatch: pytest.MonkeyPatch) -> None:
    """The record's impact start, detection and end fill F to H; I and J hold the durations."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)
    start = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
    incident = dataclasses.replace(
        listed_incident(),
        impact_started_at=start,
        detected_at=start + timedelta(minutes=20),
        impact_ended_at=start + timedelta(hours=2),
    )

    await GoogleSheetsIncidentListProjection().append_row(incident)

    assert sheet.data_rows()[0][5:] == ["2026-10-01 09:00", "2026-10-01 09:20", "2026-10-01 11:00", "2:00", "0:20", "id-1"]


async def test_all_requests_of_a_call_run_in_one_thread_off_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """The lookup and the write share one thread hop, and it is not the event loop's thread."""
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().append_row(listed_incident())

    threads = {request.thread for request in sheet.requests}
    assert len(threads) == 1
    assert threads != {threading.get_ident()}


@pytest.mark.parametrize("rows", [[], [listed_row()]], ids=["appended", "rewritten"])
async def test_the_written_row_gets_date_and_elapsed_formats(monkeypatch: pytest.MonkeyPatch, rows: list[list[str]]) -> None:
    """After the write, F-H of that row are yyyy-mm-dd hh:mm and I-J [h]:mm; other columns keep theirs."""
    sheet = FakeSheetsService(rows)
    install_sheet(monkeypatch, sheet)

    await GoogleSheetsIncidentListProjection().append_row(listed_incident())

    date_time = {"type": "DATE_TIME", "pattern": "yyyy-mm-dd hh:mm"}
    elapsed = {"type": "TIME", "pattern": "[h]:mm"}
    assert [sheet.number_format(2, column) for column in "FGHIJ"] == [date_time] * 3 + [elapsed] * 2
    assert sheet.number_format(2, "K") is None
