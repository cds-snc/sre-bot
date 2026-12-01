"""render_transcript and format_incident_time: the one rendering of an incident conversation for a model."""

from datetime import UTC, datetime

import pytest

from features.incident.core.api import TranscriptMessage, format_incident_time, render_transcript

pytestmark = pytest.mark.unit

ZONE = "America/Toronto"
SUMMER = datetime(2025, 8, 17, 17, 2, tzinfo=UTC)
WINTER = datetime(2025, 2, 13, 12, 35, tzinfo=UTC)


@pytest.mark.parametrize(
    ("moment", "zone", "expected"),
    [
        (SUMMER, ZONE, "2025-08-17 13:02 EDT"),
        (WINTER, ZONE, "2025-02-13 07:35 EST"),
        (datetime(2025, 8, 18, 3, 59, tzinfo=UTC), ZONE, "2025-08-17 23:59 EDT"),
        (SUMMER, "UTC", "2025-08-17 17:02 UTC"),
    ],
    ids=["summer", "winter", "day-boundary", "utc"],
)
def test_a_time_carries_its_date_and_the_zones_abbreviation(moment: datetime, zone: str, expected: str) -> None:
    """An incident can span days or a daylight-saving change, so a clock time alone is ambiguous."""
    assert format_incident_time(moment, zone) == expected


def test_without_a_zone_each_line_is_the_author_and_the_text_in_order() -> None:
    """No zone means no times, even for messages that carry one."""
    messages = [
        TranscriptMessage(author="Alertmanager", text="ALARM: 5xx", posted_at=SUMMER, is_bot=True),
        TranscriptMessage(author="Ada", text="rolling back"),
    ]

    assert render_transcript(messages) == "Alertmanager: ALARM: 5xx\nAda: rolling back"


def test_with_a_zone_each_line_starts_with_its_time_when_known() -> None:
    """A message the platform gave no time keeps its place, without a stamp."""
    messages = [
        TranscriptMessage(author="Ada", text="prod is down", posted_at=SUMMER),
        TranscriptMessage(author="Bob", text="on it"),
    ]

    assert render_transcript(messages, time_zone=ZONE) == "[2025-08-17 13:02 EDT] Ada: prod is down\nBob: on it"


@pytest.mark.parametrize("zone", [None, ZONE])
def test_no_messages_render_as_nothing(zone: str | None) -> None:
    assert render_transcript([], time_zone=zone) == ""
