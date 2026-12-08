"""The incident list row: columns A-E as the legacy writer wrote them, F-J the impact times and durations, K the id.

Pure functions, no stubs. The pinned values are what the legacy list writer
wrote for the same inputs (date, ``=HYPERLINK`` report, product, status,
``=HYPERLINK`` channel), so people and formulas reading the sheet see no change.
Free text is never evaluated by the sheet: a plain-text cell starting with a
formula character (or its full-width form) is written with a leading apostrophe,
and text inside a ``HYPERLINK`` string has its quotes doubled. F, G and H are the
record's impact start, detection and impact end in UTC; I and J are the elapsed
time to recovery and to detection. The row lookup reads the E:K values: an id in
K wins, then (empty K) an id in F, then (empty K and F) the channel in E.
"""

import dataclasses
from datetime import UTC, datetime, timedelta, timezone

import pytest

from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters.list_rows import channel_id_from_row_formula, guard_text, list_row, row_index_for
from tests.factories.incident_list_sheet import CHANNEL_FORMULA, CHANNEL_LINK, REPORT_FORMULA, REPORT_URL, listed_incident

pytestmark = pytest.mark.unit


def _row(**kwargs: object) -> list[str]:
    incident = listed_incident(**kwargs)  # type: ignore[arg-type]
    return list_row(
        incident, channel_link=CHANNEL_LINK if incident.conversation else None, channel_label="2026-10-01-database-outage"
    )


NO_TIMES = ["", "", "", "", ""]


def test_row_matches_the_legacy_writer_and_ends_with_the_incident_id() -> None:
    """Columns A-E are the legacy values byte for byte; F-J are empty without times; K carries the id."""
    assert _row() == ["2026-10-01", REPORT_FORMULA, "Notify", "In Progress", CHANNEL_FORMULA, *NO_TIMES, "id-1"]


def _timed(**times: datetime | None) -> list[str]:
    incident = dataclasses.replace(listed_incident(), **times)  # type: ignore[arg-type]
    return list_row(incident, channel_link=None, channel_label=None)


START = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)


def test_times_are_written_in_utc_to_the_minute() -> None:
    """F, G and H are the impact start, detection and impact end as UTC YYYY-MM-DD HH:MM."""
    eastern = timezone(timedelta(hours=-4))
    row = _timed(
        impact_started_at=START,
        detected_at=datetime(2026, 10, 1, 6, 5, 59, tzinfo=eastern),
        impact_ended_at=datetime(2026, 10, 2, 12, 30, tzinfo=UTC),
    )

    assert row[5:8] == ["2026-10-01 09:00", "2026-10-01 10:05", "2026-10-02 12:30"]


def test_durations_are_elapsed_hours_and_minutes() -> None:
    """I is the impact end minus its start and J the detection minus the start, hours beyond 24 kept."""
    row = _timed(
        impact_started_at=START,
        detected_at=START + timedelta(minutes=5),
        impact_ended_at=START + timedelta(hours=27, minutes=30),
    )

    assert row[8:10] == ["27:30", "0:05"]


def test_a_missing_time_leaves_its_cell_and_its_durations_empty() -> None:
    """Without a start there is no duration; without an end only that duration is empty."""
    assert _timed(detected_at=START)[5:10] == ["", "2026-10-01 09:00", "", "", ""]
    assert _timed(impact_started_at=START, detected_at=START + timedelta(hours=1))[5:10] == [
        "2026-10-01 09:00",
        "2026-10-01 10:00",
        "",
        "",
        "1:00",
    ]


def test_a_negative_duration_is_left_empty() -> None:
    """An end or detection before the start is shown as entered, but no duration is computed from it."""
    row = _timed(impact_started_at=START, detected_at=START - timedelta(minutes=1), impact_ended_at=START - timedelta(hours=1))

    assert row[8:10] == ["", ""]


@pytest.mark.parametrize("status", list(IncidentStatus))
def test_status_cell_is_the_stored_status_string(status: IncidentStatus) -> None:
    """Column D is the status value, whatever the status."""
    assert _row(status=status)[3] == status.value


def test_date_is_the_utc_day_of_the_declaration() -> None:
    """A declaration late in the evening in another zone still dates by UTC."""
    late = datetime(2026, 10, 1, 23, 30, tzinfo=timezone(timedelta(hours=-5)))
    incident = dataclasses.replace(listed_incident(), declared_at=late)

    assert late.astimezone(UTC).day == 2
    assert list_row(incident, channel_link=None, channel_label=None)[0] == "2026-10-02"


def test_incident_without_report_conversation_or_product_gets_blank_and_plain_cells() -> None:
    """Missing parts are blank cells or the plain title, never a refusal."""
    row = _row(report=False, channel=None, product=None)

    assert row == ["2026-10-01", "Database outage", "", "In Progress", "", *NO_TIMES, "id-1"]


@pytest.mark.parametrize("lead", ["=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠"])
def test_plain_text_starting_with_a_formula_character_is_written_as_text(lead: str) -> None:
    """Each OWASP leading character, and the full-width forms, gets a leading apostrophe."""
    assert guard_text(f"{lead}SUM(A1)") == f"'{lead}SUM(A1)"


@pytest.mark.parametrize("text", ["Database outage", "", "a=b", "Notify-2", " =spaced"])
def test_other_text_is_unchanged(text: str) -> None:
    """Only a leading character matters; the rest of the text is left as typed."""
    assert guard_text(text) == text


def test_guard_applies_to_the_plain_title_and_the_product() -> None:
    """The cells that are plain text (title without a report, product) are guarded."""
    row = _row(report=False, product="=cmd()", title="@evil")

    assert row[1] == "'@evil"
    assert row[2] == "'=cmd()"


def test_quotes_inside_a_hyperlink_are_doubled() -> None:
    """A title cannot close the formula's string: its quotes are doubled."""
    row = _row(title='say "hi"')

    assert row[1] == f'=HYPERLINK("{REPORT_URL}", "say ""hi""")'


@pytest.mark.parametrize(
    ("formula", "channel_id"),
    [
        (CHANNEL_FORMULA, "C123"),
        ('=HYPERLINK("https://slack.com/app_redirect?channel=C9Z&team=T1", "#x")', "C9Z"),
        ('=HYPERLINK("https://slack.com/app_redirect?team=T1&channel=C9Z", "#x")', "C9Z"),
        ('=HYPERLINK("https://example.slack.com/archives/C777", "#x")', "C777"),
        ("#plain", None),
        ("", None),
    ],
)
def test_channel_id_is_read_from_the_channel_formula(formula: str, channel_id: str | None) -> None:
    """Both link forms the sheet has held carry the channel id; anything else has none."""
    assert channel_id_from_row_formula(formula) == channel_id


HEADER = ["Channel", "start-of-impact time", "detection time", "end-of-impact time", "ttr", "ttd", "Incident id"]


def _ek(channel: str = "", f: str = "", k: str = "") -> list[str]:
    """One row of the E:K values: the channel cell, F, the four time cells left empty, and K."""
    return [channel, f, "", "", "", "", k]


def test_row_is_found_by_the_incident_id_in_k() -> None:
    """The first row whose K is the id is the incident's; the number is 1-based sheet rows."""
    rows = [HEADER, _ek(CHANNEL_FORMULA, k="other"), _ek(k="id-1")]

    assert row_index_for("id-1", "C123", rows) == (3, False)


def test_row_without_k_is_found_by_the_id_in_f() -> None:
    """A row written before the key moved to K holds the id in F; it is a fallback match."""
    rows = [HEADER, _ek(CHANNEL_FORMULA, f="id-1")]

    assert row_index_for("id-1", "C123", rows) == (2, True)


def test_row_without_k_or_f_is_found_by_its_channel_id() -> None:
    """A legacy row (empty F and K) whose E formula names the channel is the last fallback."""
    rows = [HEADER, _ek(CHANNEL_FORMULA)]

    assert row_index_for("id-1", "C123", rows) == (2, True)


def test_id_in_f_wins_over_an_earlier_channel_row() -> None:
    """The id is a stronger fallback than the channel."""
    rows = [HEADER, _ek(CHANNEL_FORMULA), _ek(CHANNEL_FORMULA, f="id-1")]

    assert row_index_for("id-1", "C123", rows) == (3, True)


@pytest.mark.parametrize(
    "row",
    [_ek(CHANNEL_FORMULA, k="other"), _ek(CHANNEL_FORMULA, f="other"), _ek(CHANNEL_FORMULA, f="2026-10-01 09:00")],
)
def test_channel_fallback_never_takes_a_row_with_a_key_or_a_value_in_f(row: list[str]) -> None:
    """A row keyed by another incident, or holding anything in F, is not the channel's legacy row."""
    assert row_index_for("id-1", "C123", [HEADER, row]) is None


def test_id_in_f_is_ignored_on_a_row_keyed_by_another_incident() -> None:
    """K decides a row's incident once it is set."""
    assert row_index_for("id-1", "C123", [HEADER, _ek(f="id-1", k="other")]) is None


def test_k_match_wins_over_earlier_fallback_rows() -> None:
    """A later row keyed by the id beats earlier rows found by F or by channel."""
    rows = [HEADER, _ek(CHANNEL_FORMULA), _ek(f="id-1"), _ek(CHANNEL_FORMULA, k="id-1")]

    assert row_index_for("id-1", "C123", rows) == (4, False)


def test_no_match_and_no_channel() -> None:
    """No id, and no channel to fall back on, means no row."""
    assert row_index_for("id-1", "C123", [HEADER, _ek(k="x")]) is None
    assert row_index_for("id-1", None, [HEADER, _ek(CHANNEL_FORMULA)]) is None


def test_the_header_never_matches() -> None:
    """Row 1 holds names, never a key."""
    assert row_index_for("Incident id", None, [HEADER]) is None
