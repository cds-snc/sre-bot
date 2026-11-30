"""Pinning tests for the floppy-disk reaction events that capture incident timeline entries.

The event types are the durable entry points, so each test sends the Events API callback
Slack would send through ``slack_bolt.App.dispatch``. The listeners are the rebuilt
``incident.response`` plugin's, attached ahead of the legacy handlers as production attaches
them. The external edges are faked: the Slack Web API (the reacted message, its permalink,
the author's profile; the reader's async client is an awaited view of the same fake) and the
Docs service holding the incident report. The plugin's scope opener resolves an in-memory
record store holding the channel's legacy incident with its report linked. Assertions are
on the report's timeline section as a reader of the document sees it (linked times written
``[time](url)``) and on the Web API calls; never on how the section edit is computed.

Named change, cited where a pin was edited (TASK-145.9.2, N1, kind b, human 2026-11-30): the
incident and its report are found by record, never by the channel's name or bookmark, so a
channel without an incident record causes no Slack call at all. A message missing its
author's name or its file's link is saved (N10, kind a); no earlier pin covered it.
"""

from collections.abc import Iterator
from typing import Any, cast

import pytest
from slack_sdk.web.async_client import AsyncWebClient

from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.slack import SlackIncidentTranscriptReader
from features.incident.response import plugin, providers
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.factories.incident import GOOGLE_TENANT, SLACK_TENANT, incident_scopes, seed_legacy_incident

from .conftest import (
    CHANNEL_ID,
    INCIDENT_CHANNEL_NAME,
    REPORT_DOCUMENT_ID,
    REPORT_URL,
    TIMELINE_PLACEHOLDER,
    USER_ID,
    AwaitedSlackClient,
    IncidentSurface,
    attach_rebuilt_listeners_first,
)

pytestmark = pytest.mark.integration

AUTHOR_ID = "U0AUTHOR"
ROLLBACK = {"ts": "1760000300.000100", "user": AUTHOR_ID, "text": "Rolled back the deploy"}
ALERT = {"ts": "1760000000.000100", "user": AUTHOR_ID, "text": "Error rate alert fired"}
ROLLBACK_ENTRY = (
    " ➡️ [2025-10-09 04:58:20 ET](https://cds.slack.com/archives/C0INCIDENT/p1760000300000100) Jane Doe: Rolled back the deploy\n"
)
ALERT_ENTRY = (
    " ➡️ [2025-10-09 04:53:20 ET](https://cds.slack.com/archives/C0INCIDENT/p1760000000000100) Jane Doe: Error rate alert fired\n"
)


REPLY = {"ts": "1760000350.000100", "thread_ts": ALERT["ts"], "user": AUTHOR_ID, "text": "Replying in the thread"}
REPLY_ENTRY = (
    " ➡️ [2025-10-09 04:59:10 ET](https://cds.slack.com/archives/C0INCIDENT/p1760000350000100) Jane Doe: Replying in the thread\n"
)


def permalink(ts: str) -> str:
    return f"https://cds.slack.com/archives/{CHANNEL_ID}/p{ts.replace('.', '')}"


OTHER_CHANNEL_ID = "C0NORECORD"


@pytest.fixture
def surface(incident_surface: IncidentSurface, monkeypatch: pytest.MonkeyPatch) -> Iterator[IncidentSurface]:
    """An incident channel whose report has an empty timeline, with messages posted by Jane Doe."""
    incident_surface.google.add_timeline_report()
    client = incident_surface.slack.client
    client.replies["conversations_info"] = {"ok": True, "channel": {"id": OTHER_CHANNEL_ID, "name": INCIDENT_CHANNEL_NAME}}
    client.replies["users_profile_get"] = {"ok": True, "profile": {"real_name": "Jane Doe", "display_name": "jane"}}
    messages = {message["ts"]: message for message in (ROLLBACK, ALERT, REPLY)}
    client.replies["reactions_get"] = lambda **request: {
        "ok": True,
        "type": "message",
        "message": dict(messages[request["timestamp"]]),
    }
    client.replies["chat_getPermalink"] = lambda **request: {"ok": True, "permalink": permalink(request["message_ts"])}

    records = InMemoryRecordStore()
    seed_legacy_incident(records, CHANNEL_ID, report_url=REPORT_URL)
    reader = SlackIncidentTranscriptReader(cast(AsyncWebClient, AwaitedSlackClient(client)))
    monkeypatch.setattr(providers, "incident_transcript_reader", lambda: reader)
    load_plugin_catalogues(plugin.register_i18n_resources)
    incident_surface.provider.set_scope_opener(
        incident_scopes(records, tenants={WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT})
    )
    plugin.register_slack_commands(incident_surface.provider)
    attach_rebuilt_listeners_first(incident_surface)
    yield incident_surface
    reset_translation_service()


def react(
    surface: IncidentSurface, event_type: str, message: dict[str, str], reaction: str = "floppy_disk", channel: str = CHANNEL_ID
) -> Any:
    """Send the ``reaction_added`` or ``reaction_removed`` callback for ``reaction`` on ``message``."""
    return surface.slack.event(
        {
            "type": event_type,
            "user": USER_ID,
            "reaction": reaction,
            "item_user": message["user"],
            "item": {"type": "message", "channel": channel, "ts": message["ts"]},
            "event_ts": "1760000400.000100",
        }
    )


def timeline(surface: IncidentSurface) -> str:
    """The report text between the timeline placeholder line and the ``Trigger`` heading."""
    report = surface.google.docs.linked_text(REPORT_DOCUMENT_ID)
    return report.split(f"{TIMELINE_PLACEHOLDER}\n", 1)[1].split("Trigger\n", 1)[0]


def test_floppy_disk_reaction_appends_the_message_to_the_report_timeline(surface: IncidentSurface) -> None:
    """A floppy disk on a message in an incident channel adds one linked, attributed entry to the timeline."""
    response = react(surface, "reaction_added", ROLLBACK)

    assert response.status == 200
    assert timeline(surface) == "\n" + ROLLBACK_ENTRY


def test_floppy_disk_reactions_keep_the_timeline_in_chronological_order(surface: IncidentSurface) -> None:
    """Saving a later message first and an earlier one second still lists them oldest first."""
    react(surface, "reaction_added", ROLLBACK)
    react(surface, "reaction_added", ALERT)

    assert timeline(surface) == "\n" + ALERT_ENTRY + ROLLBACK_ENTRY


def test_floppy_disk_reaction_on_a_saved_message_leaves_the_report_unchanged(surface: IncidentSurface) -> None:
    """A second floppy disk on a message already in the timeline writes nothing to the report."""
    react(surface, "reaction_added", ROLLBACK)
    react(surface, "reaction_added", ROLLBACK)

    assert timeline(surface) == "\n" + ROLLBACK_ENTRY
    assert len(surface.google.docs.edits) == 1


def test_floppy_disk_reaction_retries_when_the_report_changed_underneath(surface: IncidentSurface) -> None:
    """A write refused because someone else edited the report is redone from a fresh read, once."""
    surface.google.docs.concurrent_edits = 1

    react(surface, "reaction_added", ROLLBACK)

    assert timeline(surface) == "\n" + ROLLBACK_ENTRY
    assert len(surface.google.docs.edits) == 2


def test_floppy_disk_reaction_on_a_thread_reply_saves_the_reply_not_its_parent(surface: IncidentSurface) -> None:
    """A floppy disk on a reply in a thread captures that reply, even where channel history would answer with the parent."""
    surface.slack.client.replies["conversations_history"] = {"ok": True, "messages": [dict(ALERT)], "has_more": True}
    surface.slack.client.replies["conversations_replies"] = {"ok": True, "messages": [dict(ALERT), dict(REPLY)]}

    react(surface, "reaction_added", REPLY)

    assert timeline(surface) == "\n" + REPLY_ENTRY


def test_floppy_disk_reaction_that_cannot_be_saved_tells_the_reacting_user(surface: IncidentSurface) -> None:
    """When every write loses to another editor, nothing is claimed: the user who reacted gets a private notice in both languages."""
    surface.google.docs.concurrent_edits = 3

    react(surface, "reaction_added", ROLLBACK)

    assert timeline(surface) == "\n"
    notices = [request for name, request in surface.slack.client.calls if name == "chat_postEphemeral"]
    assert [(notice["channel"], notice["user"]) for notice in notices] == [(CHANNEL_ID, USER_ID)]
    assert permalink(ROLLBACK["ts"]) in notices[0]["text"]
    assert "incident timeline" in notices[0]["text"]
    assert "chronologie de l'incident" in notices[0]["text"]


@pytest.mark.parametrize(
    ("message", "shown"),
    [
        ({"subtype": "bot_message", "username": "Deploy bot", "text": "Deployed"}, "Deploy bot: Deployed"),
        ({"user": "U0NONAME", "text": "Deployed"}, "U0NONAME: Deployed"),
        ({"user": AUTHOR_ID, "text": "Deployed", "files": [{"file_access": "check_file_info"}]}, "Jane Doe: Deployed"),
    ],
    ids=["bot post without a user", "author without a real name", "file without a link"],
)
def test_floppy_disk_on_a_message_missing_its_author_or_file_link_is_captured(
    surface: IncidentSurface, message: dict[str, Any], shown: str
) -> None:
    """Each is saved with what Slack gives: the bot's name, the user id, or no file line."""
    client = surface.slack.client
    client.replies["reactions_get"] = {"ok": True, "type": "message", "message": {"ts": ROLLBACK["ts"], **message}}
    if message.get("user") == "U0NONAME":
        client.replies["users_profile_get"] = {"ok": True, "profile": {"real_name": "", "display_name": ""}}

    react(surface, "reaction_added", ROLLBACK)

    assert timeline(surface).rstrip("\n").endswith(f") {shown}")


def test_floppy_disk_removal_deletes_the_message_from_the_timeline(surface: IncidentSurface) -> None:
    """Removing the floppy disk takes that message's entry out and keeps the others."""
    react(surface, "reaction_added", ALERT)
    react(surface, "reaction_added", ROLLBACK)

    response = react(surface, "reaction_removed", ROLLBACK)

    assert response.status == 200
    assert timeline(surface) == "\n" + ALERT_ENTRY


def test_floppy_disk_removal_of_an_unsaved_message_leaves_the_report_unchanged(surface: IncidentSurface) -> None:
    """Removing a floppy disk from a message that is not in the timeline writes nothing."""
    react(surface, "reaction_added", ALERT)

    react(surface, "reaction_removed", ROLLBACK)

    assert timeline(surface) == "\n" + ALERT_ENTRY
    assert len(surface.google.docs.edits) == 1


@pytest.mark.parametrize("event_type", ["reaction_added", "reaction_removed"])
def test_floppy_disk_reaction_in_a_channel_without_an_incident_makes_no_slack_call(
    surface: IncidentSurface, event_type: str
) -> None:
    """Whatever the channel is named (``incident-*`` here), no incident record means an ack and nothing else."""
    response = react(surface, event_type, ROLLBACK, channel=OTHER_CHANNEL_ID)

    assert response.status == 200
    assert surface.slack.client.calls == []
    assert surface.google.docs.edits == []


@pytest.mark.parametrize("event_type", ["reaction_added", "reaction_removed"])
def test_other_reaction_is_acknowledged_without_any_call(surface: IncidentSurface, event_type: str) -> None:
    """Any other emoji is only acknowledged: no Web API call and no report edit."""
    response = react(surface, event_type, ROLLBACK, reaction="white_check_mark")

    assert response.status == 200
    assert surface.slack.client.calls == []
    assert surface.google.docs.edits == []
