"""``plan_rebuild`` decides, from the list sheet's A:K rows and the rebuilt rows, what a rebuild writes.

Pure function over plain lists: the sheet's rows as read (the header is row 1)
and one ``RebuiltRow`` per incident, eleven cells each. A row keyed by the
incident id in K keeps its position; so does a row written while the key was in
F (found by the id in F, which moves to K) and a legacy row with neither, found
through its channel link; each is written only when a cell differs. A second row
for a placed incident is a duplicate to clear; an incident with no row is
appended after the last row; a row matching no incident is left as it is and
listed. The plan is blocked when it would append rows while rows stay unmatched,
the signature of a row its key could not find.
"""

import pytest

from features.incident.core.adapters.list_rows import RebuiltRow, plan_rebuild

pytestmark = pytest.mark.unit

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
TIMES = ("2026-10-01 09:00", "", "2026-10-01 11:00", "2:00", "")
NO_CHANGE = (0,) * 11


def _channel(channel_id: str) -> str:
    return f'=HYPERLINK("https://slack.com/app_redirect?channel={channel_id}&team=T0", "#name")'


def _row(incident_id: str, *, status: str = "Open", channel_id: str = "C1") -> RebuiltRow:
    cells = ("2026-10-01", "Title", "Notify", status, _channel(channel_id), *TIMES, incident_id)
    return RebuiltRow(incident_id=incident_id, channel_id=channel_id, cells=cells)


def _sheet(*cells: object, f: str = "", key: str = "") -> list[object]:
    """A sheet row: the five legacy cells, F, empty G to J, K."""
    return [*cells, f, "", "", "", "", key]


def _changed(*columns: int) -> tuple[int, ...]:
    return tuple(1 if column in columns else 0 for column in range(11))


def test_a_keyed_row_with_the_same_cells_is_not_written() -> None:
    """Nothing differs, so nothing is written; the row counts as keyed."""
    plan = plan_rebuild([HEADER, list(_row("id-1").cells)], [_row("id-1")])

    assert plan.writes == ()
    assert plan.keyed == 1
    assert plan.changed_cells == NO_CHANGE
    assert not plan.blocked


def test_a_keyed_row_with_a_stale_status_is_rewritten_in_place() -> None:
    """The record's status wins at the row's own position; only column D counts as changed."""
    stale = list(_row("id-2", status="Open", channel_id="C2").cells)
    plan = plan_rebuild([HEADER, list(_row("id-1").cells), stale], [_row("id-1"), _row("id-2", status="Closed", channel_id="C2")])

    assert plan.writes == ((3, _row("id-2", status="Closed", channel_id="C2").cells),)
    assert plan.changed_cells == _changed(3)


def test_a_row_with_the_id_in_f_is_rekeyed_in_place() -> None:
    """A row written while the key was in F is the incident's row; F gets the impact start and K the id."""
    early = _sheet("2026-10-01", "Title", "Notify", "Open", _channel("C1"), f="id-1")
    plan = plan_rebuild([HEADER, early], [_row("id-1")])

    assert plan.writes == ((2, _row("id-1").cells),)
    assert (plan.found_by_f, plan.keyed, plan.found_by_channel) == (1, 0, 0)
    assert plan.changed_cells == _changed(5, 7, 8, 10)


def test_a_legacy_row_found_by_its_channel_gains_the_id_in_place() -> None:
    """A row with empty F and K whose channel link names the incident's channel is that incident's row."""
    legacy = _sheet("2026-10-01", "Title", "Notify", "Open", _channel("C1"))
    plan = plan_rebuild([HEADER, legacy], [_row("id-1")])

    assert plan.writes == ((2, _row("id-1").cells),)
    assert plan.found_by_channel == 1
    assert plan.keyed == 0
    assert plan.changed_cells == _changed(5, 7, 8, 10)


def test_a_value_in_f_that_is_no_id_hides_the_row_from_the_channel_fallback() -> None:
    """A row whose F holds a time is not taken by channel: it is unmatched, and the incident is appended (blocked)."""
    timed = _sheet("2026-10-01", "Title", "Notify", "Open", _channel("C1"), f="2026-10-01 09:00")
    plan = plan_rebuild([HEADER, timed], [_row("id-1")])

    assert plan.unmatched == (2,)
    assert plan.appended == ("id-1",)
    assert plan.blocked


def test_an_incident_without_a_row_is_appended_after_the_last_row() -> None:
    """Appends go below every existing row, in the rebuilt order."""
    plan = plan_rebuild(
        [HEADER, list(_row("id-1").cells)], [_row("id-1"), _row("id-2", channel_id="C2"), _row("id-3", channel_id="C3")]
    )

    assert plan.writes == ((3, _row("id-2", channel_id="C2").cells), (4, _row("id-3", channel_id="C3").cells))
    assert plan.appended == ("id-2", "id-3")


def test_a_second_row_for_an_incident_is_cleared() -> None:
    """Duplicates by K, by an id in F, and an unkeyed row on a placed incident's channel are cleared; the keyed row stays."""
    row = list(_row("id-1").cells)
    early_twin = _sheet("2026-10-01", "Title", "Notify", "Open", "#x", f="id-1")
    legacy_twin = _sheet("2026-10-01", "Title", "Notify", "Open", _channel("C1"))
    plan = plan_rebuild([HEADER, row, list(row), early_twin, legacy_twin], [_row("id-1")])

    assert plan.cleared == (3, 4, 5)
    assert plan.writes == ()
    assert plan.unmatched == ()


def test_a_row_matching_no_incident_is_left_and_listed() -> None:
    """A row nobody can key is never written or cleared; its number is reported."""
    stray = _sheet("2025-01-01", "Hand-added", "", "Closed", "#somewhere")
    plan = plan_rebuild([HEADER, stray, list(_row("id-1").cells)], [_row("id-1")])

    assert plan.unmatched == (2,)
    assert plan.writes == ()
    assert not plan.blocked


def test_blank_rows_are_neither_matched_nor_listed() -> None:
    """A fully blank row (a cleared duplicate of an earlier run) is ignored."""
    plan = plan_rebuild([HEADER, [""] * 11, [], list(_row("id-1").cells)], [_row("id-1")])

    assert plan.unmatched == ()
    assert plan.cleared == ()


def test_appending_while_rows_stay_unmatched_blocks_the_plan() -> None:
    """A legacy row whose channel cell is plain text cannot be keyed; appending its incident would duplicate it."""
    plain = _sheet("2024-01-01", "Old outage", "Notify", "Closed", "#2024-01-01-old-outage")
    plan = plan_rebuild([HEADER, plain], [_row("id-old", channel_id="C9")])

    assert plan.unmatched == (2,)
    assert plan.appended == ("id-old",)
    assert plan.blocked


@pytest.mark.parametrize("where", ["k", "f"])
def test_a_row_of_a_kept_incident_is_neither_written_nor_unmatched(where: str) -> None:
    """An incident the run could not read keeps its row (keyed in K, or by an id in F) untouched; it does not block."""
    kept = _sheet("2026-10-01", "Title", "Notify", "Open", _channel("C8"), **{"key" if where == "k" else "f": "id-unreadable"})
    plan = plan_rebuild([HEADER, kept], [_row("id-2", channel_id="C2")], kept_ids={"id-unreadable"})

    assert plan.unmatched == ()
    assert plan.appended == ("id-2",)
    assert not plan.blocked


def test_the_header_row_is_never_matched() -> None:
    """Row 1 is the header, even when a cell of it looks like a key."""
    plan = plan_rebuild([[*HEADER[:10], "id-1"]], [_row("id-1")])

    assert plan.writes == ((2, _row("id-1").cells),)
    assert plan.appended == ("id-1",)


def test_an_empty_sheet_appends_from_row_two() -> None:
    """A sheet with no rows at all (no header read back) still starts its rows at row 2."""
    plan = plan_rebuild([], [_row("id-1")])

    assert plan.writes == ((2, _row("id-1").cells),)


def test_cells_read_as_numbers_compare_as_text() -> None:
    """The values API may return a number for a cell; it compares by its text."""
    numeric = ["2026-10-01", "Title", 2024, "Open", _channel("C1"), *TIMES, "id-1"]
    row = RebuiltRow(
        incident_id="id-1", channel_id="C1", cells=("2026-10-01", "Title", "2024", "Open", _channel("C1"), *TIMES, "id-1")
    )

    plan = plan_rebuild([HEADER, numeric], [row])

    assert plan.writes == ()
