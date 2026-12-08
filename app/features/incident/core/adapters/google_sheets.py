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
"""

import asyncio
import dataclasses
import re
from typing import TYPE_CHECKING, Literal

import structlog
from googleapiclient.errors import HttpError

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters.list_rows import list_row, row_index_for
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
_APPENDED_ROW = re.compile(r"!A(\d+)")

# The cells one change writes on a row keyed in K: the full row, D, or F to J.
type _Cells = Literal["row", "status", "times"]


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


def _time_formats(target: int, first: int, last: int) -> list[SheetsRequest]:
    """Number formats for F-H (date and time) and I-J (elapsed hours) of rows ``first`` to ``last``, as ``list_row`` writes them."""
    requests: list[SheetsRequest] = []
    formats: tuple[tuple[int, int, Literal["DATE_TIME", "TIME"], str], ...] = (
        (5, 8, "DATE_TIME", "yyyy-mm-dd hh:mm"),
        (8, 10, "TIME", "[h]:mm"),
    )
    for start, end, kind, pattern in formats:
        grid: GridRange = {
            "sheetId": target,
            "startRowIndex": first - 1,
            "endRowIndex": last,
            "startColumnIndex": start,
            "endColumnIndex": end,
        }
        requests.append(
            {
                "repeatCell": {
                    "range": grid,
                    "cell": {"userEnteredFormat": {"numberFormat": {"type": kind, "pattern": pattern}}},
                    "fields": "userEnteredFormat.numberFormat",
                }
            }
        )
    return requests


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

    async def _upsert(self, operation: str, incident: Incident, *, cells: _Cells) -> OperationResult[None]:
        spreadsheet_id = get_incident_core_settings().list_sheet_id
        if not spreadsheet_id:
            return OperationResult.permanent_error(
                "incident_core.list_sheet_id is not configured", ErrorCode.CONFIG_NOT_CONFIGURED
            )
        if get_google_workspace_settings().tenant is None:
            return OperationResult.permanent_error("google_workspace.tenant is not configured", ErrorCode.CONFIG_NOT_CONFIGURED)
        conversation = incident.conversation
        if conversation is not None and conversation.system is not WorkplaceSystem.SLACK:
            return OperationResult.permanent_error(
                f"The incident list cannot link a conversation on {conversation.system.value}", ErrorCode.UNSUPPORTED_OPERATION
            )
        row = list_row(
            incident,
            channel_link=slack_conversation_link(conversation) if conversation is not None else None,
            channel_label=slack_conversation_label(incident) if conversation is not None else None,
        )
        try:
            await asyncio.to_thread(_write_row, spreadsheet_id, incident, row, cells=cells)
        except (HttpError, GoogleCredentialsRefused) as exc:
            if isinstance(exc, HttpError) and exc.resp.status == 400 and _UNPARSABLE_RANGE in str(exc):
                logger.warning("incident_list_projection_failed", operation=operation, error_code=ErrorCode.RANGE_NOT_FOUND)
                return OperationResult.error(
                    status=OperationStatus.NOT_FOUND,
                    message="The incident list has no Sheet1 tab",
                    error_code=ErrorCode.RANGE_NOT_FOUND,
                )
            status, error_code, retry_after = classify_google_error(exc)
            logger.warning(
                "incident_list_projection_failed",
                operation=operation,
                status=status.value,
                error_code=error_code,
                retry_after=retry_after,
            )
            return OperationResult.error(
                status=status, message=_failure_message(exc), error_code=error_code, retry_after=retry_after
            )
        return OperationResult.success(None)


def _failure_message(exc: HttpError | GoogleCredentialsRefused) -> str:
    """Name the failure without the request: an ``HttpError`` text carries the request url, which holds the sheet id."""
    return f"Google Sheets request failed: {exc.resp.status}" if isinstance(exc, HttpError) else str(exc)
