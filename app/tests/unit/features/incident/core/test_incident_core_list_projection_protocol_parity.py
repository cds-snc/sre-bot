"""One behaviour suite for every IncidentListProjection: the Google Sheets adapter and the in-memory fake.

The adapter runs over a stateful Sheets stand-in at the gateway factory with
stubbed settings; the fake is built bare and its rows are read from itself. Each
test runs against both, so a consumer tested on the fake sees the adapter's
rules: a repeated ``append_row`` converges on one row, ``update_status`` on an
unknown incident writes that incident's full row with the status, two incidents
are two rows, a later append rewrites the same row with the record's times,
``update_times`` writes only the times of a keyed row, so a status written in
between is kept whatever status the time change's copy holds, and the rows are
those ``list_rows`` builds. ``rebuild`` follows one plan in both: a dry run
writes nothing, an apply rewrites rows in place and appends the rest, a second
apply plans no write, a row keyed by an id in F gets it moved to K, and a
blocked plan is not applied.
"""

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from contracts.operations.status import OperationStatus
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters import slack
from features.incident.core.adapters.google_sheets import GoogleSheetsIncidentListProjection
from features.incident.core.adapters.in_memory import InMemoryIncidentListProjection
from features.incident.core.adapters.list_rows import list_row
from features.incident.core.api import IncidentListProjection, IncidentListRebuild
from tests.factories.incident_list_sheet import CHANNEL_LINK, FakeSheetsService, install_sheet, listed_incident

pytestmark = pytest.mark.unit


@dataclass
class Subject:
    projection: IncidentListProjection
    rebuild: IncidentListRebuild
    rows: Callable[[], list[list[str]]]


def _adapter(monkeypatch: pytest.MonkeyPatch) -> Subject:
    sheet = FakeSheetsService()
    install_sheet(monkeypatch, sheet)
    adapter = GoogleSheetsIncidentListProjection()
    return Subject(adapter, adapter, sheet.data_rows)


def _fake(monkeypatch: pytest.MonkeyPatch) -> Subject:
    monkeypatch.setattr(slack, "get_slack_settings", lambda: SimpleNamespace(tenant=SimpleNamespace(team_id="T0SLACK")))
    fake = InMemoryIncidentListProjection()
    return Subject(fake, fake, lambda: fake.rows)


@pytest.fixture(params=[_adapter, _fake], ids=["google_sheets", "in_memory"])
def subject(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Subject:
    build: Callable[[pytest.MonkeyPatch], Subject] = request.param
    return build(monkeypatch)


def test_both_implementations_satisfy_the_protocol(subject: Subject) -> None:
    """Consumers type against the Protocol; the adapter and the fake are runtime instances of it."""
    assert isinstance(subject.projection, IncidentListProjection)
    assert isinstance(subject.rebuild, IncidentListRebuild)


async def test_appending_twice_leaves_one_row(subject: Subject) -> None:
    """A retried or repeated append converges: the incident has one row."""
    incident = listed_incident()

    first = await subject.projection.append_row(incident)
    second = await subject.projection.append_row(incident)

    assert first.status is second.status is OperationStatus.SUCCESS
    assert len(subject.rows()) == 1


async def test_status_update_of_an_unknown_incident_writes_its_row(subject: Subject) -> None:
    """A missing row is re-written in full, carrying the status asked for."""
    incident = listed_incident()

    result = await subject.projection.update_status(incident, IncidentStatus.CLOSED)

    assert result.status is OperationStatus.SUCCESS
    assert subject.rows() == [
        list_row(
            listed_incident(status=IncidentStatus.CLOSED), channel_link=CHANNEL_LINK, channel_label="2026-10-01-database-outage"
        )
    ]


async def test_status_update_changes_only_the_status_of_an_existing_row(subject: Subject) -> None:
    """After an append, the status update leaves one row with the new status in D."""
    incident = listed_incident()
    await subject.projection.append_row(incident)

    await subject.projection.update_status(incident, IncidentStatus.REVIEWED)

    (row,) = subject.rows()
    assert row[3] == "Reviewed"
    assert row[10] == "id-1"


async def test_two_incidents_are_two_rows(subject: Subject) -> None:
    """Rows are keyed by incident id: another incident never overwrites the first."""
    await subject.projection.append_row(listed_incident("id-1"))
    await subject.projection.append_row(listed_incident("id-2", channel="C999"))

    assert [row[10] for row in subject.rows()] == ["id-1", "id-2"]


async def test_a_time_change_rewrites_the_row(subject: Subject) -> None:
    """A second append after the record gained a time writes it to F, on the same row."""
    incident = listed_incident()
    await subject.projection.append_row(incident)

    await subject.projection.append_row(dataclasses.replace(incident, impact_started_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC)))

    (row,) = subject.rows()
    assert row[5] == "2026-10-01 09:00"


async def test_a_time_update_writes_the_times_of_a_keyed_row(subject: Subject) -> None:
    """``update_times`` after an append leaves one row whose F holds the new time."""
    incident = listed_incident()
    await subject.projection.append_row(incident)

    result = await subject.projection.update_times(
        dataclasses.replace(incident, impact_started_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC))
    )

    assert result.status is OperationStatus.SUCCESS
    (row,) = subject.rows()
    assert row[5] == "2026-10-01 09:00"


async def test_a_time_update_from_an_older_copy_keeps_a_newer_status(subject: Subject) -> None:
    """Status Closed lands first; the time change's copy still says In Progress; D stays Closed and F gets the time."""
    incident = listed_incident()
    await subject.projection.append_row(incident)
    await subject.projection.update_status(incident, IncidentStatus.CLOSED)

    await subject.projection.update_times(
        dataclasses.replace(incident, impact_started_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC))
    )

    (row,) = subject.rows()
    assert row[3] == "Closed"
    assert row[5] == "2026-10-01 09:00"


async def test_a_status_update_keeps_the_times_a_time_update_wrote(subject: Subject) -> None:
    """The other order: the times land, then a status change; F keeps the time."""
    incident = listed_incident()
    await subject.projection.append_row(incident)
    await subject.projection.update_times(
        dataclasses.replace(incident, impact_started_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC))
    )

    await subject.projection.update_status(incident, IncidentStatus.CLOSED)

    (row,) = subject.rows()
    assert (row[3], row[5]) == ("Closed", "2026-10-01 09:00")


async def test_a_time_update_of_an_unknown_incident_writes_its_row(subject: Subject) -> None:
    """With no row, ``update_times`` writes the full row once."""
    incident = dataclasses.replace(listed_incident(), detected_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC))

    await subject.projection.update_times(incident)

    assert subject.rows() == [list_row(incident, channel_link=CHANNEL_LINK, channel_label="2026-10-01-database-outage")]


async def test_a_dry_run_rebuild_writes_nothing(subject: Subject) -> None:
    """The plan names the missing incident; the rows are unchanged."""
    await subject.projection.append_row(listed_incident("id-1"))
    before = [list(row) for row in subject.rows()]

    result = await subject.rebuild.rebuild([listed_incident("id-1"), listed_incident("id-2", channel="C2")], apply=False)

    assert result.data is not None and result.data.appended == ("id-2",)
    assert subject.rows() == before


async def test_an_applied_rebuild_rewrites_in_place_and_converges(subject: Subject) -> None:
    """A stale status is corrected where it is, a missing incident appended; a second apply plans no write."""
    await subject.projection.append_row(listed_incident("id-1", status=IncidentStatus.OPEN))
    incidents = [listed_incident("id-1", status=IncidentStatus.CLOSED), listed_incident("id-2", channel="C2")]

    await subject.rebuild.rebuild(incidents, apply=True)
    again = await subject.rebuild.rebuild(incidents, apply=True)

    assert [(row[10], row[3]) for row in subject.rows()] == [("id-1", "Closed"), ("id-2", "In Progress")]
    assert again.data is not None and again.data.writes == ()


async def test_a_blocked_rebuild_is_not_applied(subject: Subject) -> None:
    """A row nothing keys plus an incident to append: nothing is written."""
    await subject.projection.append_row(listed_incident("id-other", channel="C7"))
    before = [list(row) for row in subject.rows()]

    result = await subject.rebuild.rebuild([listed_incident("id-1")], apply=True)

    assert result.data is not None and result.data.blocked
    assert subject.rows() == before


async def test_a_rebuild_moves_an_id_in_f_to_k(subject: Subject) -> None:
    """A row written while the key was in F is found by it; the apply empties F and keys the row in K."""
    await subject.projection.append_row(listed_incident("id-1"))
    row = subject.rows()[0]
    row[5], row[10] = "id-1", ""

    result = await subject.rebuild.rebuild([listed_incident("id-1")], apply=True)

    assert result.data is not None and result.data.found_by_f == 1
    assert [(row[5], row[10]) for row in subject.rows()] == [("", "id-1")]
