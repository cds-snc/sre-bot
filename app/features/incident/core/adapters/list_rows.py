"""The incident list sheet's row format and row lookup, shared by the Sheets adapter and its fake.

One row per incident, eleven columns: A the UTC declared date, B the report as a
``HYPERLINK`` (the plain title without a report), C the product, D the status,
E the channel as a ``HYPERLINK`` (empty without a conversation), F the impact
start, G the detection and H the impact end (UTC ``YYYY-MM-DD HH:MM``, empty when
unset), I the time to recovery (H - F) and J the time to detect (G - F) as
elapsed ``H:MM`` (empty when an input is unset or the result is negative), and K
the incident id, which is the key rows are found by. Columns A-E are the legacy
writer's format byte for byte. Rows written before the key moved to K hold the
id in F; legacy rows hold neither, and are found by their channel. Free text is
never evaluated by the sheet: a plain-text cell starting with a formula
character is written as text, and text placed inside a formula has its quotes
doubled (decisions/workplace-systems.md, rule 5). ``plan_rebuild`` decides what a
rebuild writes, keeping every row where it is. Pure functions; no I/O.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from features.incident.core.domain import Incident

_FORMULA_LEADS = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")
_CHANNEL_ID = re.compile(r"(?:[?&]channel=|/archives/)([A-Za-z0-9]+)")


def guard_text(value: str) -> str:
    """Return ``value`` as a plain-text cell: a leading formula character gets a leading apostrophe."""
    return f"'{value}" if value.startswith(_FORMULA_LEADS) else value


def _hyperlink(url: str, label: str) -> str:
    return f'=HYPERLINK("{url.replace(chr(34), chr(34) * 2)}", "{label.replace(chr(34), chr(34) * 2)}")'


def list_row(incident: Incident, *, channel_link: str | None, channel_label: str | None) -> list[str]:
    """Return the incident's six cells; ``channel_link`` and ``channel_label`` are both set or both ``None``."""
    report_url = incident.report.url if incident.report is not None else None
    title = _hyperlink(report_url, incident.title) if report_url else guard_text(incident.title)
    channel = _hyperlink(channel_link, f"#{channel_label}") if channel_link and channel_label is not None else ""
    return [
        incident.declared_at.astimezone(UTC).strftime("%Y-%m-%d"),
        title,
        guard_text(incident.product or ""),
        incident.status.value,
        channel,
        _when(incident.impact_started_at),
        _when(incident.detected_at),
        _when(incident.impact_ended_at),
        _elapsed(incident.impact_started_at, incident.impact_ended_at),
        _elapsed(incident.impact_started_at, incident.detected_at),
        incident.id,
    ]


def _when(moment: datetime | None) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M") if moment is not None else ""


def _elapsed(start: datetime | None, end: datetime | None) -> str:
    if start is None or end is None or end < start:
        return ""
    minutes = int((end - start).total_seconds()) // 60
    return f"{minutes // 60}:{minutes % 60:02d}"


def channel_id_from_row_formula(formula: str) -> str | None:
    """Return the Slack channel id in a channel cell's link (``app_redirect?channel=`` or ``/archives/``), else ``None``."""
    match = _CHANNEL_ID.search(formula)
    return match.group(1) if match else None


def row_index_for(incident_id: str, channel_id: str | None, rows: Sequence[Sequence[str]]) -> tuple[int, bool] | None:
    """Find the incident's row among the E:K ``rows`` (the header is row 1).

    Returns the 1-based sheet row and whether it matched through a fallback, or
    ``None``. A row whose K is the id wins; otherwise the first row with an empty
    K whose F is the id; otherwise the first row with an empty K and F whose
    channel cell names ``channel_id``.
    """
    by_f: int | None = None
    by_channel: int | None = None
    for number, cells in enumerate(rows, start=1):
        if number == 1:
            continue
        channel, f, key = _cell(cells, 0), _cell(cells, 1), _cell(cells, 6)
        if key == incident_id:
            return number, False
        if key:
            continue
        if by_f is None and f == incident_id:
            by_f = number
        elif by_channel is None and channel_id and not f and channel_id_from_row_formula(channel) == channel_id:
            by_channel = number
    fallback = by_f if by_f is not None else by_channel
    return (fallback, True) if fallback is not None else None


def _cell(cells: Sequence[str], index: int) -> str:
    return cells[index] if len(cells) > index else ""


COLUMNS = 11
_F = 5
_KEY = 10


@dataclass(frozen=True)
class RebuiltRow:
    """One incident's rebuilt row: its id, the Slack channel id its legacy row may be found by, and its eleven cells."""

    incident_id: str
    channel_id: str | None
    cells: tuple[str, ...]


@dataclass(frozen=True)
class ListRebuildPlan:
    """What a rebuild writes to the list sheet, with the counts its report gives.

    Attributes:
        writes: the 1-based sheet rows to write and their eleven cells, in row order: rows found whose cells differ,
            then appended rows.
        cleared: rows to clear, each a second row of an incident placed elsewhere.
        appended: ids of the incidents given a new row, in the order written.
        unmatched: rows that match no incident, left as they are.
        keyed: incidents whose row was found by its id in column K.
        found_by_f: incidents whose row was found by its id in column F (written before the key moved to K); the id
            moves to K.
        found_by_channel: incidents whose legacy row was found by its channel link; their row gains the id in K.
        changed_cells: per column A-K, the cells that differ in rows found (appended rows not counted).
    """

    writes: tuple[tuple[int, tuple[str, ...]], ...] = ()
    cleared: tuple[int, ...] = ()
    appended: tuple[str, ...] = ()
    unmatched: tuple[int, ...] = ()
    keyed: int = 0
    found_by_f: int = 0
    found_by_channel: int = 0
    changed_cells: tuple[int, ...] = (0,) * COLUMNS

    @property
    def blocked(self) -> bool:
        """True when rows would be appended while rows stay unmatched: an unmatched row may be an appended incident's."""
        return bool(self.appended and self.unmatched)


def plan_rebuild(
    sheet_rows: Sequence[Sequence[object]], rebuilt: Sequence[RebuiltRow], *, kept_ids: Collection[str] = ()
) -> ListRebuildPlan:
    """Plan a rebuild of the list sheet from ``sheet_rows`` (A:K as read, the header is row 1) and the ``rebuilt`` rows.

    An incident's row is the first whose K is its id; otherwise the first row with
    an empty K whose F is its id; otherwise the first row with an empty K and F
    whose channel link names its channel. It keeps its position and is written
    only when a cell differs. A later row naming a placed incident (by K, or with
    an empty K by F, or with an empty K and F by its channel) is cleared. An
    incident with no row is appended after the last row. A row naming one of
    ``kept_ids`` (incidents the run could not read) in K, or with an empty K in F,
    is left untouched, as is a row matching nothing, which is listed as unmatched.
    Blank rows are ignored.
    """
    rows = {number: _cells(cells) for number, cells in enumerate(sheet_rows, start=1) if number > 1}
    filled = {number: cells for number, cells in rows.items() if any(cells)}
    by_key: dict[str, int] = {}
    by_f: dict[str, int] = {}
    for number, cells in filled.items():
        if cells[_KEY]:
            by_key.setdefault(cells[_KEY], number)
        elif cells[_F]:
            by_f.setdefault(cells[_F], number)
    placed: set[int] = set()
    placed_channels: set[str] = set()
    writes: list[tuple[int, tuple[str, ...]]] = []
    appends: list[tuple[int, tuple[str, ...]]] = []
    appended: list[str] = []
    changed = [0] * COLUMNS
    keyed = found_by_f = found_by_channel = 0
    next_row = max(len(sheet_rows), 1) + 1
    for row in rebuilt:
        target = by_key.get(row.incident_id)
        if target is not None:
            keyed += 1
        elif (target := by_f.get(row.incident_id)) is not None:
            found_by_f += 1
        else:
            target = _by_channel(filled, placed, row.channel_id)
            found_by_channel += target is not None
        if target is None:
            appends.append((next_row, row.cells))
            appended.append(row.incident_id)
            next_row += 1
            continue
        placed.add(target)
        if row.channel_id:
            placed_channels.add(row.channel_id)
        differs = [column for column in range(COLUMNS) if filled[target][column] != row.cells[column]]
        for column in differs:
            changed[column] += 1
        if differs:
            writes.append((target, row.cells))
    placed_ids = {row.incident_id for row in rebuilt}
    cleared: list[int] = []
    unmatched: list[int] = []
    for number, cells in filled.items():
        named = cells[_KEY] or cells[_F]
        if number in placed or named in kept_ids:
            continue
        if named in placed_ids or (not named and channel_id_from_row_formula(cells[4]) in placed_channels):
            cleared.append(number)
        else:
            unmatched.append(number)
    return ListRebuildPlan(
        writes=(*sorted(writes), *appends),
        cleared=tuple(cleared),
        appended=tuple(appended),
        unmatched=tuple(unmatched),
        keyed=keyed,
        found_by_f=found_by_f,
        found_by_channel=found_by_channel,
        changed_cells=tuple(changed),
    )


def _cells(cells: Sequence[object]) -> tuple[str, ...]:
    """Eleven cells as text, padded with blanks; a number the values API returned compares by its text."""
    text = tuple("" if cell is None else str(cell) for cell in cells[:COLUMNS])
    return (*text, *("",) * (COLUMNS - len(text)))


def _by_channel(rows: dict[int, tuple[str, ...]], placed: set[int], channel_id: str | None) -> int | None:
    if not channel_id:
        return None
    return next(
        (
            number
            for number, cells in rows.items()
            if number not in placed and not cells[_KEY] and not cells[_F] and channel_id_from_row_formula(cells[4]) == channel_id
        ),
        None,
    )
