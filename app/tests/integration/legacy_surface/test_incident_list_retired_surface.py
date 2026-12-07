"""Pinning tests for the retired ``/sre incident list`` and ``/sre incident stale`` commands.

Each test sends ``/sre incident ...`` through ``slack_bolt.App.dispatch`` over the legacy
surface harness, whose external edges (Slack Web API, ``response_url``, the incidents
table, Drive, Docs and Sheets) are fakes seeded with one incident, its report and its list
row. Every form answers one private pointer in English and French, logs the use, and reads,
posts and writes nothing; the help no longer offers either command.
"""

import copy
import re
from typing import Any

import pytest
import structlog

from .conftest import CHANNEL_ID, USER_ID, IncidentSurface

pytestmark = pytest.mark.integration

EVERY_FORM = [
    ("incident list", "list"),
    ("incident list active", "list"),
    ("incident list stale", "list"),
    ("incident list --stale", "list"),
    ("incident list bogus", "list"),
    ("incident stale", "stale"),
]


def _edges(surface: IncidentSurface) -> dict[str, Any]:
    """A deep snapshot of every faked edge a listing could have touched."""
    return copy.deepcopy(
        {
            "incidents": surface.table.items(),
            "drive": vars(surface.google.drive),
            "docs": vars(surface.google.docs),
            "sheet": vars(surface.google.sheet),
        }
    )


@pytest.fixture
def seeded(incident_surface: IncidentSurface) -> IncidentSurface:
    """The channel holds one incident with its report and its list row."""
    incident_surface.table.seed()
    incident_surface.google.add_incident_report()
    return incident_surface


@pytest.mark.parametrize(("text", "command"), EVERY_FORM)
def test_every_form_answers_one_bilingual_pointer_and_touches_nothing(seeded: IncidentSurface, text: str, command: str) -> None:
    """The reply names both retired commands in both languages; no modal opens and no edge changes."""
    before = _edges(seeded)

    seeded.sre(text)

    [reply] = seeded.slack.responses
    assert "`/sre incident list` and `/sre incident stale` have been retired." in reply["text"]
    assert "`/sre incident list` et `/sre incident stale` ont été retirées." in reply["text"]
    # The provider's locale lookup is the only Slack call: a read made for every /sre command.
    assert [name for name, _ in seeded.slack.client.calls] == ["users_info"]
    assert _edges(seeded) == before


@pytest.mark.parametrize(("text", "command"), EVERY_FORM)
def test_every_form_logs_who_used_the_retired_command_and_where(seeded: IncidentSurface, text: str, command: str) -> None:
    """One event carries the command, the user and the channel, so a remaining user can be found."""
    with structlog.testing.capture_logs() as logs:
        seeded.sre(text)

    [event] = [entry for entry in logs if entry["event"] == "incident_list_retired_command"]
    assert event["command"] == command
    assert event["user_id"] == USER_ID
    assert event["channel_id"] == CHANNEL_ID


@pytest.mark.parametrize("command", ["incident help", "incident aide"])
def test_help_no_longer_offers_list_or_stale(seeded: IncidentSurface, command: str) -> None:
    """The English and French help list neither command; the product folder commands stay."""
    seeded.sre(command)

    [message] = seeded.slack.responses
    text = message["text"]
    assert re.search(r"^• list\s", text, flags=re.MULTILINE) is None
    assert re.search(r"^• stale\s*$", text, flags=re.MULTILINE) is None
    assert "`/sre incident list" not in text
    assert "`/sre incident list --stale`" not in text
    assert "• list-folders" in text
    assert '`/sre incident products create "foo bar"`' in text
