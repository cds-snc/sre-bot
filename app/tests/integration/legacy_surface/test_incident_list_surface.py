"""Pinning tests for ``/sre incident list`` and ``/sre incident stale``.

Each test sends ``/sre incident ...`` through ``slack_bolt.App.dispatch`` over the legacy
surface harness, whose external edges (Slack Web API, ``response_url``, the incidents
table, Drive, Docs and Sheets) are fakes. Three public channels exist: one quiet and old,
one old where a person posted, one young. Assertions are on what the invoker sees: the
modal and the private replies.
"""

import time
from typing import Any

import pytest

from .conftest import IncidentSurface, last_view

pytestmark = pytest.mark.integration

DAY = 24 * 60 * 60
QUIET = "C0QUIET"
BUSY = "C0BUSY"
YOUNG = "C0YOUNG"


def _channel(channel_id: str, name: str, *, days_old: int) -> dict[str, Any]:
    created = int(time.time()) - days_old * DAY
    return {"id": channel_id, "name": name, "created": created, "topic": {"value": f"topic of {channel_id}"}}


def _history(**kwargs: Any) -> dict[str, Any]:
    messages = [{"team": "T0TEAM", "user": "U1", "text": "still on it"}] if kwargs["channel"] == BUSY else []
    return {"ok": True, "messages": messages}


@pytest.fixture
def listed(incident_surface: IncidentSurface) -> IncidentSurface:
    """The workspace holds a quiet, a busy and a young incident channel, and a channel of another kind."""
    channels = [
        _channel(QUIET, "incident-2025-01-01-quiet", days_old=40),
        _channel(BUSY, "incident-2025-01-02-busy", days_old=40),
        _channel(YOUNG, "incident-2025-01-03-young", days_old=2),
        _channel("C0OTHER", "general", days_old=400),
    ]
    page = {"ok": True, "channels": channels, "response_metadata": {"next_cursor": ""}}
    incident_surface.slack.client.replies["conversations_list"] = page
    incident_surface.slack.client.replies["conversations_history"] = _history
    return incident_surface


def _mentions(view: dict[str, Any]) -> str:
    return " ".join(block["text"]["text"] for block in view["blocks"] if block["type"] == "section")


def test_stale_option_opens_a_modal_then_fills_it_with_the_quiet_channels(listed: IncidentSurface) -> None:
    """The modal opens on the command's trigger and ends naming the quiet channel, not the busy or young ones."""
    listed.sre("incident list stale")

    client = listed.slack.client
    assert len(client.calls_to("views_open")) == 1
    shown = _mentions(last_view(client))
    assert f"<#{QUIET}>" in shown
    assert BUSY not in shown
    assert YOUNG not in shown


@pytest.mark.parametrize("command", ["incident list", "incident list --stale", "incident list bogus"])
def test_legacy_only_other_options_answer_the_list_help(listed: IncidentSurface, command: str) -> None:
    """Any option but ``active`` and ``stale`` answers one private help reply and opens no modal."""
    listed.sre(command)

    [reply] = listed.slack.responses
    assert "`/sre incident list [options]`" in reply["text"]
    assert listed.slack.client.calls_to("views_open") == []


def test_legacy_only_active_option_is_a_stub(listed: IncidentSurface) -> None:
    """The ``active`` option answers that it is a future feature."""
    listed.sre("incident list active")

    [reply] = listed.slack.responses
    assert reply["text"] == "Upcoming feature: list all active incidents."


def test_legacy_only_stale_command_warns_then_opens_the_same_modal(listed: IncidentSurface) -> None:
    """``/sre incident stale`` answers its deprecation line and fills the same modal."""
    listed.sre("incident stale")

    [reply] = listed.slack.responses
    assert "`/sre incident stale` command is deprecated" in reply["text"]
    assert f"<#{QUIET}>" in _mentions(last_view(listed.slack.client))
