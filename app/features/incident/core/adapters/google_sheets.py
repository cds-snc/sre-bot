"""Google Sheets adapter of the incident core: the incident list projection.

The only module in features/incident/ that reaches Google Sheets, through
``integrations.google_workspace`` (never ``infrastructure.spreadsheets``).
``GoogleSheetsIncidentListProjection`` is the ``IncidentListProjection`` behind
``core.api``: each method runs one blocking function through ``asyncio.to_thread``
that looks the incident's row up by its id (column K, falling back to the id in
column F for rows written before the key moved to K, then to the channel in
column E for legacy rows) and then writes the change's own cells, rewrites the
row or appends it. A write that puts values in F to J also sets that row's
number formats (F-H a date and time, I-J elapsed hours), so a duration past 24
hours is never shown as a time of day. The sheet is written, never read as a
source of truth (decisions/workplace-systems.md, rule 5). Settings are read at
call time.

``rebuild`` is the ``IncidentListRebuild`` behind ``core.api``: it reads Sheet1's
A:K once to locate each incident's row by its key and plans with
``list_rows.plan_rebuild``. An apply writes the planned rows to a hidden staging
tab, reads them back, then sends one spreadsheet ``batchUpdate`` (applied all or
nothing by the API) that pastes the staged formulas into Sheet1's own rows,
clears duplicate rows, formats the dates and durations of written rows as the
bot writes them (so a later read compares equal) and deletes the staging tab;
rows keep their positions, so columns after K, other tabs and a live upsert's row number
stay valid. A failure before the swap deletes the staging tab and leaves Sheet1
untouched. A live write between the run's read of the records and its swap is
set back to the record as read until the next write or run.
"""

import asyncio
import dataclasses
import re
from collections.abc import Collection, Sequence
from typing import TYPE_CHECKING, Any, Literal

import structlog
from googleapiclient.errors import HttpError

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters.list_rows import COLUMNS, ListRebuildPlan, RebuiltRow, list_row, plan_rebuild, row_index_for
from features.incident.core.adapters.slack import slack_conversation_label, slack_conversation_link
from features.incident.core.domain import Incident
from integrations.google_workspace.client import GoogleCredentialsRefused, classify_google_error, get_sheets_service
from integrations.google_workspace.settings import get_google_workspace_settings

if TYPE_CHECKING:
    from googleapiclient._apis.sheets.v4 import (  # pyright: ignore[reportMissingModuleSource]
        GridRange,
        SheetsResource,
        ValueRange,
    )
    from googleapiclient._apis.sheets.v4 import Request as SheetsRequest  # pyright: ignore[reportMissingModuleSource]

logger = structlog.get_logger()
SHEETS_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
_INPUT: Literal["USER_ENTERED"] = "USER_ENTERED"
_UNPARSABLE_RANGE = "Unable to parse range"
_SHEET = "Sheet1"
STAGING_TAB = "incident-list-rebuild"
_APPENDED_ROW = re.compile(r"!A(\d+)")

# The cells one change writes on a row keyed in K: the full row, D, or F to J.
type _Cells = Literal["row", "status", "times"]


class _StagingMismatch(Exception):
    """The staging tab did not read back as written."""


class _NoListTab(Exception):
    """The spreadsheet has no Sheet1 tab."""


def _write_row(spreadsheet_id: str, incident: Incident, row: list[str], *, cells: _Cells) -> None:
    """Upsert the incident's row; blocking.

    Reads E:K as typed, then writes the row found: on a row keyed in K only D for
    a status change and only F:J for a time change, otherwise the whole row A:K,
    which keys a row found by a fallback; with no row, appends the full row once:
    an append has no idempotency key, so its SDK retry is off. Every write but D
    alone then formats F:J of the row.
    """
    sheets = get_sheets_service(scopes=SHEETS_SCOPES).spreadsheets()
    values = sheets.values()
    found = values.get(spreadsheetId=spreadsheet_id, range="Sheet1!E:K", valueRenderOption="FORMULA").execute()
    channel_id = incident.conversation.vendor_id if incident.conversation is not None else None
    body: ValueRange = {"values": [row]}
    match = row_index_for(incident.id, channel_id, found.get("values", []))
    if match is None:
        appended = values.append(
            spreadsheetId=spreadsheet_id, range="Sheet1!A:A", valueInputOption=_INPUT, insertDataOption="INSERT_ROWS", body=body
        ).execute(num_retries=0)
        written = _APPENDED_ROW.search(appended["updates"]["updatedRange"])
        if written is not None:
            _format_times(sheets, spreadsheet_id, int(written.group(1)))
        return
    number, by_fallback = match
    if cells == "status" and not by_fallback:
        status: list[ValueRange] = [{"range": f"Sheet1!D{number}", "values": [[row[3]]]}]
        values.batchUpdate(spreadsheetId=spreadsheet_id, body={"valueInputOption": _INPUT, "data": status}).execute()
        return
    if cells == "times" and not by_fallback:
        times: list[ValueRange] = [{"range": f"Sheet1!F{number}:J{number}", "values": [row[5:10]]}]
        values.batchUpdate(spreadsheetId=spreadsheet_id, body={"valueInputOption": _INPUT, "data": times}).execute()
    else:
        values.update(
            spreadsheetId=spreadsheet_id, range=f"Sheet1!A{number}:K{number}", valueInputOption=_INPUT, body=body
        ).execute()
    _format_times(sheets, spreadsheet_id, number)


def _format_times(sheets: SheetsResource.SpreadsheetsResource, spreadsheet_id: str, number: int) -> None:
    """Set the number formats of F:J on sheet row ``number`` of Sheet1; idempotent, so the SDK may retry it."""
    tabs = sheets.get(spreadsheetId=spreadsheet_id, fields="sheets.properties(sheetId,title)").execute()
    target = next(tab["properties"]["sheetId"] for tab in tabs["sheets"] if tab["properties"]["title"] == "Sheet1")
    sheets.batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": _time_formats(target, number, number)}).execute()


class GoogleSheetsIncidentListProjection:
    """``IncidentListProjection`` on the list spreadsheet named by ``[incident_core] list_sheet_id``."""

    async def append_row(self, incident: Incident) -> OperationResult[None]:
        """Write the incident's full row, in place when it has one, else appended."""
        return await self._upsert("append_row", incident, cells="row")

    async def update_status(self, incident: Incident, status: IncidentStatus) -> OperationResult[None]:
        """Set the Status cell of the incident's row; with no row, append the full row carrying ``status``."""
        return await self._upsert("update_status", dataclasses.replace(incident, status=status), cells="status")

    async def update_times(self, incident: Incident) -> OperationResult[None]:
        """Set F to J of the incident's keyed row; a row found by a fallback is rewritten in full, none is appended."""
        return await self._upsert("update_times", incident, cells="times")

    async def rebuild(
        self, incidents: Sequence[Incident], *, apply: bool, kept_ids: Collection[str] = ()
    ) -> OperationResult[ListRebuildPlan]:
        """Plan the sheet from ``incidents`` and, with ``apply`` and a plan that is not blocked, write it in one swap."""
        refused: OperationResult[ListRebuildPlan] | None = _refusal(incidents)
        if refused is not None:
            return refused
        spreadsheet_id = get_incident_core_settings().list_sheet_id
        rows = [rebuilt_row(incident) for incident in incidents]
        try:
            plan = await asyncio.to_thread(_rebuild, spreadsheet_id, rows, kept_ids, apply=apply)
        except _NoListTab:
            return _no_list_tab("rebuild")
        except _StagingMismatch:
            logger.warning("incident_list_projection_failed", operation="rebuild", error_code=ErrorCode.INVALID_RESPONSE)
            return OperationResult.permanent_error("The staging tab did not read back as written", ErrorCode.INVALID_RESPONSE)
        except (HttpError, GoogleCredentialsRefused) as exc:
            return _classified("rebuild", exc)
        return OperationResult.success(plan)

    async def _upsert(self, operation: str, incident: Incident, *, cells: _Cells) -> OperationResult[None]:
        refused: OperationResult[None] | None = _refusal([incident])
        if refused is not None:
            return refused
        spreadsheet_id = get_incident_core_settings().list_sheet_id
        try:
            await asyncio.to_thread(_write_row, spreadsheet_id, incident, slack_list_row(incident), cells=cells)
        except (HttpError, GoogleCredentialsRefused) as exc:
            if isinstance(exc, HttpError) and exc.resp.status == 400 and _UNPARSABLE_RANGE in str(exc):
                return _no_list_tab(operation)
            return _classified(operation, exc)
        return OperationResult.success(None)


def slack_list_row(incident: Incident) -> list[str]:
    """Return the incident's eleven cells, its conversation linked as a Slack channel."""
    conversation = incident.conversation
    return list_row(
        incident,
        channel_link=slack_conversation_link(conversation) if conversation is not None else None,
        channel_label=slack_conversation_label(incident) if conversation is not None else None,
    )


def rebuilt_row(incident: Incident) -> RebuiltRow:
    """Return the incident's rebuilt row, with the Slack channel id its legacy row may be found by."""
    channel_id = incident.conversation.vendor_id if incident.conversation is not None else None
    return RebuiltRow(incident_id=incident.id, channel_id=channel_id, cells=tuple(slack_list_row(incident)))


def _refusal[T](incidents: Sequence[Incident]) -> OperationResult[T] | None:
    """Refuse before any request: no sheet id, no Google tenant, or a conversation the list cannot link."""
    if not get_incident_core_settings().list_sheet_id:
        return OperationResult.permanent_error("incident_core.list_sheet_id is not configured", ErrorCode.CONFIG_NOT_CONFIGURED)
    if get_google_workspace_settings().tenant is None:
        return OperationResult.permanent_error("google_workspace.tenant is not configured", ErrorCode.CONFIG_NOT_CONFIGURED)
    for incident in incidents:
        conversation = incident.conversation
        if conversation is not None and conversation.system is not WorkplaceSystem.SLACK:
            return OperationResult.permanent_error(
                f"The incident list cannot link a conversation on {conversation.system.value}", ErrorCode.UNSUPPORTED_OPERATION
            )
    return None


def _no_list_tab[T](operation: str) -> OperationResult[T]:
    logger.warning("incident_list_projection_failed", operation=operation, error_code=ErrorCode.RANGE_NOT_FOUND)
    return OperationResult.error(
        status=OperationStatus.NOT_FOUND, message="The incident list has no Sheet1 tab", error_code=ErrorCode.RANGE_NOT_FOUND
    )


def _classified[T](operation: str, exc: HttpError | GoogleCredentialsRefused) -> OperationResult[T]:
    status, error_code, retry_after = classify_google_error(exc)
    logger.warning(
        "incident_list_projection_failed",
        operation=operation,
        status=status.value,
        error_code=error_code,
        retry_after=retry_after,
    )
    return OperationResult.error(status=status, message=_failure_message(exc), error_code=error_code, retry_after=retry_after)


def _rebuild(spreadsheet_id: str, rows: list[RebuiltRow], kept_ids: Collection[str], *, apply: bool) -> ListRebuildPlan:
    """Read Sheet1, plan, and with ``apply`` write the plan through the staging tab and one swap; blocking."""
    sheets = get_sheets_service(scopes=SHEETS_SCOPES).spreadsheets()
    found = sheets.get(spreadsheetId=spreadsheet_id, fields="sheets.properties(sheetId,title,gridProperties.rowCount)").execute()
    tabs = {sheet["properties"]["title"]: sheet["properties"] for sheet in found.get("sheets", [])}
    if _SHEET not in tabs:
        raise _NoListTab
    read = (
        sheets.values()
        .get(
            spreadsheetId=spreadsheet_id,
            range=f"{_SHEET}!A:K",
            valueRenderOption="FORMULA",
            dateTimeRenderOption="FORMATTED_STRING",
        )
        .execute()
    )
    plan = plan_rebuild(read.get("values", []), rows, kept_ids=kept_ids)
    leftover: int | None = tabs.get(STAGING_TAB, {}).get("sheetId")
    if not apply or plan.blocked or not (plan.writes or plan.cleared or leftover is not None):
        return plan
    target = tabs[_SHEET]["sheetId"]
    row_count = tabs[_SHEET].get("gridProperties", {}).get("rowCount", 0)
    if plan.writes:
        new_id = max(tab["sheetId"] for tab in tabs.values()) + 1
        staging: int | None = _stage(sheets, spreadsheet_id, plan, leftover, new_id)
        dropped = staging
    else:
        staging, dropped = None, leftover
    swap = _swap(plan, target, staging, row_count, dropped)
    try:
        sheets.batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": swap}).execute(num_retries=0)
    except Exception:
        if staging is not None:
            _drop_staging(sheets, spreadsheet_id, staging)
        raise
    return plan


def _stage(
    sheets: SheetsResource.SpreadsheetsResource, spreadsheet_id: str, plan: ListRebuildPlan, leftover: int | None, staging: int
) -> int:
    """Add the hidden staging tab with id ``staging`` (replacing one a crashed run left), formatted as Sheet1's rows are,
    write the planned rows and read them back as Sheet1 is read; its id."""
    requests: list[SheetsRequest] = [] if leftover is None else [{"deleteSheet": {"sheetId": leftover}}]
    last = plan.writes[-1][0]
    requests.append(
        {
            "addSheet": {
                "properties": {
                    "sheetId": staging,
                    "title": STAGING_TAB,
                    "hidden": True,
                    "gridProperties": {"rowCount": last, "columnCount": COLUMNS},
                }
            }
        }
    )
    for first, final in _blocks([number for number, _ in plan.writes]):
        requests.append(_date_format(staging, first, final))
        requests.extend(_time_formats(staging, first, final))
    sheets.batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": requests}).execute(num_retries=0)
    try:
        data: list[ValueRange] = [
            {"range": f"'{STAGING_TAB}'!A{number}:K{number}", "values": [list(cells)]} for number, cells in plan.writes
        ]
        sheets.values().batchUpdate(spreadsheetId=spreadsheet_id, body={"valueInputOption": _INPUT, "data": data}).execute()
        check = (
            sheets.values()
            .get(
                spreadsheetId=spreadsheet_id,
                range=f"'{STAGING_TAB}'!A:K",
                valueRenderOption="FORMULA",
                dateTimeRenderOption="FORMATTED_STRING",
            )
            .execute()
        )
        _validate(check.get("values", []), plan)
    except Exception:
        _drop_staging(sheets, spreadsheet_id, staging)
        raise
    return staging


def _validate(values: Sequence[Sequence[Any]], plan: ListRebuildPlan) -> None:
    """Every planned row reads back with each of its cells as planned, and no other row holds a value."""
    planned = dict(plan.writes)
    for number, cells in enumerate(values, start=1):
        read = tuple(str(cell) for cell in cells[:COLUMNS]) + ("",) * (COLUMNS - len(cells[:COLUMNS]))
        expected = planned.get(number)
        if expected is None:
            if any(read):
                raise _StagingMismatch
            continue
        if read != tuple(expected):
            raise _StagingMismatch
    if len(values) < max(planned):
        raise _StagingMismatch


def _swap(plan: ListRebuildPlan, target: int, staging: int | None, row_count: int, dropped: int | None) -> list[SheetsRequest]:
    """The one batch that moves the staged rows into Sheet1, formats their times, clears duplicates, dates appended rows
    and deletes the ``dropped`` tab (the staging tab, or one a crashed run left)."""
    requests: list[SheetsRequest] = []
    numbers = [number for number, _ in plan.writes]
    if numbers and numbers[-1] > row_count:
        requests.append({"appendDimension": {"sheetId": target, "dimension": "ROWS", "length": numbers[-1] - row_count}})
    if staging is not None:
        for first, last in _blocks(numbers):
            source: GridRange = {"sheetId": staging, **_rows(first, last)}
            destination: GridRange = {"sheetId": target, **_rows(first, last)}
            requests.append({"copyPaste": {"source": source, "destination": destination, "pasteType": "PASTE_FORMULA"}})
            requests.extend(_time_formats(target, first, last))
    for number in plan.cleared:
        requests.append({"updateCells": {"range": {"sheetId": target, **_rows(number, number)}, "fields": "userEnteredValue"}})
    if plan.appended:
        requests.append(_date_format(target, numbers[-len(plan.appended)], numbers[-1]))
    if dropped is not None:
        requests.append({"deleteSheet": {"sheetId": dropped}})
    return requests


def _date_format(sheet: int, first: int, last: int) -> SheetsRequest:
    """The ``yyyy-mm-dd`` date format on column A of rows ``first`` to ``last``."""
    dates: GridRange = {**_rows(first, last), "sheetId": sheet, "endColumnIndex": 1}
    return {
        "repeatCell": {
            "range": dates,
            "cell": {"userEnteredFormat": {"numberFormat": {"type": "DATE", "pattern": "yyyy-mm-dd"}}},
            "fields": "userEnteredFormat.numberFormat",
        }
    }


def _rows(first: int, last: int) -> GridRange:
    """Columns A-K of the 1-based sheet rows ``first`` to ``last``."""
    return {"startRowIndex": first - 1, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": COLUMNS}


def _time_formats(target: int, first: int, last: int) -> list[SheetsRequest]:
    """Number formats for F-H (date and time) and I-J (elapsed hours) of rows ``first`` to ``last``, as ``list_row`` writes them."""
    requests: list[SheetsRequest] = []
    formats: tuple[tuple[int, int, Literal["DATE_TIME", "TIME"], str], ...] = (
        (5, 8, "DATE_TIME", "yyyy-mm-dd hh:mm"),
        (8, 10, "TIME", "[h]:mm"),
    )
    for start, end, kind, pattern in formats:
        cells: GridRange = {**_rows(first, last), "sheetId": target, "startColumnIndex": start, "endColumnIndex": end}
        requests.append(
            {
                "repeatCell": {
                    "range": cells,
                    "cell": {"userEnteredFormat": {"numberFormat": {"type": kind, "pattern": pattern}}},
                    "fields": "userEnteredFormat.numberFormat",
                }
            }
        )
    return requests


def _blocks(numbers: Sequence[int]) -> list[tuple[int, int]]:
    """Group sorted row numbers into contiguous (first, last) runs."""
    blocks: list[tuple[int, int]] = []
    for number in numbers:
        if blocks and blocks[-1][1] == number - 1:
            blocks[-1] = (blocks[-1][0], number)
        else:
            blocks.append((number, number))
    return blocks


def _drop_staging(sheets: SheetsResource.SpreadsheetsResource, spreadsheet_id: str, staging: int) -> None:
    """Delete the staging tab after a failed run, best effort: the next run deletes a tab left behind."""
    try:
        sheets.batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": [{"deleteSheet": {"sheetId": staging}}]}).execute(
            num_retries=0
        )
    except HttpError, GoogleCredentialsRefused:
        logger.warning("incident_list_rebuild_staging_left", operation="rebuild")


def _failure_message(exc: HttpError | GoogleCredentialsRefused) -> str:
    """Name the failure without the request: an ``HttpError`` text carries the request url, which holds the sheet id."""
    return f"Google Sheets request failed: {exc.resp.status}" if isinstance(exc, HttpError) else str(exc)
