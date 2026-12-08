"""A stateful stand-in for the Google Sheets values API holding the incident list sheet.

``FakeSheetsService`` answers the four calls the incident list projection makes
(``get``, ``update``, ``batchUpdate``, ``append`` on ``spreadsheets().values()``)
over an in-memory grid of eleven-column rows (A-K), and records every request with its
keyword arguments, the ``num_retries`` its ``execute`` received and the thread it
ran on. For the rebuild it also holds tabs by title and answers
``spreadsheets().get`` (the tabs' properties) and ``spreadsheets().batchUpdate``
(addSheet, deleteSheet, appendDimension, copyPaste, updateCells, repeatCell),
applied all or nothing as the API documents, keeping each cell's number format;
``fail_on`` names a request kind whose batch fails with a 500, and
``staging_read`` replaces what a read of a tab other than Sheet1 returns.
"""

import copy
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from googleapiclient.errors import HttpError

from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters import google_sheets, slack
from features.incident.core.domain import ConversationReference, Incident, ReportReference

COLUMNS = 11
HEADER = [
    "Date",
    "Name",
    "Team",
    "Status",
    "Channel",
    "start-of-impact time",
    "detection time",
    "end-of-impact time",
    "ttr (time to recovery)",
    "ttd (time to detect)",
    "Incident id",
]


@dataclass
class Request:
    """One recorded request: the method, its keyword arguments, execute's retries and the thread."""

    method: str
    kwargs: dict[str, Any]
    num_retries: int | None = None
    thread: int = 0


@dataclass
class _Pending:
    run: Callable[[], dict[str, Any]]
    request: Request
    log: list[Request] = field(default_factory=list)

    def execute(self, num_retries: int | None = None) -> dict[str, Any]:
        self.request.num_retries = num_retries
        self.request.thread = threading.get_ident()
        self.log.append(self.request)
        return self.run()


class FakeSheetsService:
    """The Sheets service surface the projection uses, over ``rows`` (the header row is row 1)."""

    def __init__(self, rows: list[list[str]] | None = None) -> None:
        self.rows: list[list[str]] = [list(HEADER)] + [_padded(row) for row in rows or []]
        self.requests: list[Request] = []
        self.tabs: dict[str, Tab] = {"Sheet1": Tab(sheet_id=0, rows=self.rows)}
        self.fail_on: str | None = None
        self.staging_read: list[list[str]] | None = None

    def spreadsheets(self) -> Spreadsheets:
        return Spreadsheets(self)

    def values(self) -> FakeSheetsService:
        return self

    def _pending(self, method: str, kwargs: dict[str, Any], run: Callable[[], dict[str, Any]]) -> _Pending:
        return _Pending(run=run, request=Request(method=method, kwargs=kwargs), log=self.requests)

    def get(self, **kwargs: Any) -> _Pending:
        def run() -> dict[str, Any]:
            title, first, last = _parse_range(kwargs["range"])
            if title not in self.tabs:
                raise _http_error(400, b"Unable to parse range: " + kwargs["range"].encode())
            if title != "Sheet1" and self.staging_read is not None:
                return {"values": self.staging_read}
            return {"values": [_trimmed(row[first : last + 1]) for row in self.tabs[title].rows]}

        return self._pending("get", kwargs, run)

    def update(self, **kwargs: Any) -> _Pending:
        def run() -> dict[str, Any]:
            self._set(kwargs["range"], kwargs["body"]["values"])
            return {}

        return self._pending("update", kwargs, run)

    def batchUpdate(self, **kwargs: Any) -> _Pending:  # noqa: N802 - the Sheets API's name
        def run() -> dict[str, Any]:
            for entry in kwargs["body"]["data"]:
                self._set(entry["range"], entry["values"])
            return {}

        return self._pending("batchUpdate", kwargs, run)

    def append(self, **kwargs: Any) -> _Pending:
        def run() -> dict[str, Any]:
            first = len(self.rows) + 1
            self.rows.extend(_padded(row) for row in kwargs["body"]["values"])
            return {"updates": {"updatedRange": f"Sheet1!A{first}:K{len(self.rows)}"}}

        return self._pending("append", kwargs, run)

    def _set(self, a1_range: str, values: list[list[str]]) -> None:
        match = re.fullmatch(r"(?:'([^']+)'|Sheet1)!([A-K])(\d+)(?::([A-K])\d+)?", a1_range)
        assert match is not None, a1_range
        rows = self.tabs[match.group(1) or "Sheet1"].rows
        column, row = ord(match.group(2)) - ord("A"), int(match.group(3)) - 1
        while len(rows) <= row:
            rows.append([""] * COLUMNS)
        for offset, value in enumerate(values[0]):
            rows[row][column + offset] = value

    def tab(self, title: str) -> Tab | None:
        """The tab with ``title``, if the spreadsheet has one."""
        return self.tabs.get(title)

    def seed(self, rows: list[list[str]]) -> None:
        """Replace the rows below the header."""
        self.rows[1:] = [_padded(row) for row in rows]

    def data_rows(self) -> list[list[str]]:
        """Every row below the header."""
        return self.rows[1:]

    def sent(self, method: str) -> list[Request]:
        """The recorded requests of one method."""
        return [request for request in self.requests if request.method == method]

    def number_format(self, row: int, column: str) -> Any:
        """The number format set on a cell of Sheet1 (1-based row, column letter), or ``None``."""
        return self.tabs["Sheet1"].formats.get((row - 1, ord(column) - ord("A")), {}).get("numberFormat")


@dataclass
class Tab:
    """One tab: its id, its rows (row 1 first), whether it is hidden, its grid size and the formats set on it."""

    sheet_id: int
    rows: list[list[str]]
    hidden: bool = False
    row_count: int = 1000
    formats: dict[tuple[int, int], Any] = field(default_factory=dict)


class Spreadsheets:
    """``spreadsheets()``: the tabs' properties, the atomic batchUpdate, and ``values()``."""

    def __init__(self, service: FakeSheetsService) -> None:
        self._service = service

    def values(self) -> FakeSheetsService:
        return self._service

    def get(self, **kwargs: Any) -> _Pending:
        service = self._service

        def run() -> dict[str, Any]:
            return {
                "sheets": [
                    {"properties": {"sheetId": tab.sheet_id, "title": title, "gridProperties": {"rowCount": tab.row_count}}}
                    for title, tab in service.tabs.items()
                ]
            }

        return service._pending("spreadsheets.get", kwargs, run)

    def batchUpdate(self, **kwargs: Any) -> _Pending:  # noqa: N802 - the Sheets API's name
        service = self._service

        def run() -> dict[str, Any]:
            requests = kwargs["body"]["requests"]
            if service.fail_on is not None and any(service.fail_on in request for request in requests):
                raise _http_error(500)
            tabs = copy.deepcopy(service.tabs)
            replies = [_apply(tabs, request) for request in requests]
            service.tabs.clear()
            service.tabs.update(tabs)
            service.rows = tabs["Sheet1"].rows if "Sheet1" in tabs else service.rows
            return {"replies": replies}

        return service._pending("spreadsheets.batchUpdate", kwargs, run)


def _apply(tabs: dict[str, Tab], request: dict[str, Any]) -> dict[str, Any]:
    """Apply one batchUpdate request to ``tabs``; an invalid one raises a 400, as the API refuses the whole batch."""
    by_id = {tab.sheet_id: title for title, tab in tabs.items()}
    if "addSheet" in request:
        properties = request["addSheet"]["properties"]
        if properties["title"] in tabs:
            raise _http_error(400, b"A sheet with that name already exists")
        sheet_id = properties.get("sheetId", max(by_id) + 1)
        if sheet_id in by_id:
            raise _http_error(400, b"A sheet with that id already exists")
        rows = properties.get("gridProperties", {}).get("rowCount", 1000)
        tabs[properties["title"]] = Tab(sheet_id=sheet_id, rows=[], hidden=properties.get("hidden", False), row_count=rows)
        return {"addSheet": {"properties": {"sheetId": sheet_id, "title": properties["title"]}}}
    if "deleteSheet" in request:
        title = by_id.get(request["deleteSheet"]["sheetId"])
        if title is None:
            raise _http_error(400, b"No sheet with that id")
        del tabs[title]
        return {}
    if "appendDimension" in request:
        tabs[by_id[request["appendDimension"]["sheetId"]]].row_count += request["appendDimension"]["length"]
        return {}
    if "copyPaste" in request:
        source, target = request["copyPaste"]["source"], request["copyPaste"]["destination"]
        assert request["copyPaste"]["pasteType"] == "PASTE_FORMULA"
        from_rows, to_tab = tabs[by_id[source["sheetId"]]].rows, tabs[by_id[target["sheetId"]]]
        height = source["endRowIndex"] - source["startRowIndex"]
        if target["startRowIndex"] + height > to_tab.row_count:
            raise _http_error(400, b"Range exceeds grid limits")
        for offset in range(height):
            cells = (
                _padded(list(from_rows[source["startRowIndex"] + offset]))
                if source["startRowIndex"] + offset < len(from_rows)
                else [""] * COLUMNS
            )
            row = target["startRowIndex"] + offset
            while len(to_tab.rows) <= row:
                to_tab.rows.append([""] * COLUMNS)
            to_tab.rows[row][:COLUMNS] = cells[:COLUMNS]
        return {}
    if "updateCells" in request:
        grid = request["updateCells"]["range"]
        assert request["updateCells"]["fields"] == "userEnteredValue" and "rows" not in request["updateCells"]
        tab = tabs[by_id[grid["sheetId"]]]
        for row in range(grid["startRowIndex"], grid["endRowIndex"]):
            if row < len(tab.rows):
                for column in range(grid["startColumnIndex"], grid["endColumnIndex"]):
                    tab.rows[row][column] = ""
        return {}
    if "repeatCell" in request:
        grid = request["repeatCell"]["range"]
        tab = tabs[by_id[grid["sheetId"]]]
        for row in range(grid["startRowIndex"], grid["endRowIndex"]):
            for column in range(grid["startColumnIndex"], grid["endColumnIndex"]):
                tab.formats[(row, column)] = request["repeatCell"]["cell"]["userEnteredFormat"]
        return {}
    raise AssertionError(f"unexpected request {request}")


def _parse_range(a1_range: str) -> tuple[str, int, int]:
    match = re.fullmatch(r"(?:'([^']+)'|(Sheet1))!([A-K]):([A-K])", a1_range)
    assert match is not None, a1_range
    return match.group(1) or match.group(2), ord(match.group(3)) - ord("A"), ord(match.group(4)) - ord("A")


def _http_error(status: int, content: bytes = b"{}") -> HttpError:
    class FakeResp(dict):
        def __init__(self) -> None:
            super().__init__()
            self.status = status
            self.reason = "boom"

    return HttpError(resp=FakeResp(), content=content)


def _padded(row: list[str]) -> list[str]:
    return [*row, *([""] * (COLUMNS - len(row)))]


def _trimmed(cells: list[str]) -> list[str]:
    trimmed = list(cells)
    while trimmed and trimmed[-1] == "":
        trimmed.pop()
    return trimmed


SHEET_ID = "SHEET-ID-SECRET"
REPORT_URL = "https://docs.google.com/document/d/abc/edit"
CHANNEL_LINK = "https://slack.com/app_redirect?channel=C123&team=T0SLACK"
CHANNEL_FORMULA = f'=HYPERLINK("{CHANNEL_LINK}", "#2026-10-01-database-outage")'
REPORT_FORMULA = f'=HYPERLINK("{REPORT_URL}", "Database outage")'


def sheet_row(a: str, b: str, c: str, d: str, e: str, *, f: str = "", key: str = "") -> list[str]:
    """One A:K row: the five legacy cells, F (empty, a time or a stray id), the four time cells empty, and K."""
    return [a, b, c, d, e, f, "", "", "", "", key]


def listed_row(status: str = "In Progress", incident_id: str = "id-1") -> list[str]:
    """The row ``listed_incident`` writes with ``status``: legacy cells, no times, the id in K."""
    return ["2026-10-01", REPORT_FORMULA, "Notify", status, CHANNEL_FORMULA, "", "", "", "", "", incident_id]


def listed_incident(
    incident_id: str = "id-1",
    *,
    title: str = "Database outage",
    status: IncidentStatus = IncidentStatus.IN_PROGRESS,
    product: str | None = "Notify",
    channel: str | None = "C123",
    report: bool = True,
) -> Incident:
    """An incident declared 2026-10-01 12:00 UTC, with a Slack channel, report and product unless left out."""
    return Incident(
        id=incident_id,
        title=title,
        status=status,
        declared_by="U0DECLARER",
        declared_at=datetime(2026, 10, 1, 12, 0, tzinfo=UTC),
        security_incident=False,
        product=product,
        conversation=ConversationReference(system=WorkplaceSystem.SLACK, tenant="T0SLACK", vendor_id=channel)
        if channel
        else None,
        report=ReportReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="abc", url=REPORT_URL)
        if report
        else None,
    )


def install_sheet(
    monkeypatch: pytest.MonkeyPatch,
    service: FakeSheetsService,
    *,
    sheet_id: str = SHEET_ID,
    google_tenant: bool = True,
    team_id: str | None = "T0SLACK",
) -> MagicMock:
    """Replace the gateway factory, the settings getters and the Slack tenant; return the factory mock."""
    factory = MagicMock(return_value=service)
    monkeypatch.setattr(google_sheets, "get_sheets_service", factory)
    tenant = SimpleNamespace(customer_id="C0GOOGLE") if google_tenant else None
    monkeypatch.setattr(google_sheets, "get_google_workspace_settings", lambda: SimpleNamespace(tenant=tenant))
    monkeypatch.setattr(google_sheets, "get_incident_core_settings", lambda: SimpleNamespace(list_sheet_id=sheet_id))
    slack_tenant = SimpleNamespace(team_id=team_id) if team_id is not None else None
    monkeypatch.setattr(slack, "get_slack_settings", lambda: SimpleNamespace(tenant=slack_tenant))
    return factory
