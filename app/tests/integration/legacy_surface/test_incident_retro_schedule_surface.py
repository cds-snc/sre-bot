"""Pinning tests for the retro scheduling view opened by ``/sre incident schedule``.

Each test opens the view with ``/sre incident schedule``, sent through
``slack_bolt.App.dispatch``, and reads every id it sends back from the opened view. The
view shows two user pickers prefilled from the record (who must attend, who is invited)
and previews who cannot be counted on. Submitting books one meeting titled from the
record in the instance languages, posts one channel notice and sends one Sentinel event;
the outcome view shows the meeting link. A second submission shows the booked meeting and
announces nothing more. The channel's incident is a legacy record that cannot keep the
meeting reference, so the booking stands without it. A channel with no incident is
answered privately, and a refused booking shows a failure view.

Stubs: the plugin's scope opener resolves an in-memory record store holding the channel's
legacy incident; the postmortem providers return the core in-memory conversation (Alice,
Bob and the bot as members, each person with an email), the attendee directory over it
and the in-memory holiday calendar (no holidays); the meeting scheduler and calendar
availability are the real Google Calendar adapters on a test calendar id, reached through
the faked Google client factory, whose calendar refuses an id already inserted as Google
does; Sentinel is faked at the client's ``send_event``. The slot depends on today's date,
so it is asserted by its rules (a weekday, 30 minutes, after the chosen delay), never by
a frozen clock.
"""

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import IncidentCoreSettings
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation, SeededAccount
from features.incident.core.api import build_meeting_scheduler
from features.incident.postmortem import plugin, providers
from features.incident.postmortem.adapters.attendees import ConversationAttendeeDirectory
from features.incident.postmortem.adapters.in_memory import InMemoryHolidayCalendar
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.factories.incident import (
    GOOGLE_TENANT,
    SLACK_TENANT,
    incident_scopes,
    record_incident_store,
    seed_legacy_incident,
    slack_conversation,
)

from .conftest import (
    CHANNEL_ID,
    EVENT_LINK,
    REPORT_DOCUMENT_ID,
    REPORT_URL,
    TRIGGER_ID,
    USER_ID,
    VIEW_ID,
    IncidentSurface,
    attach_rebuilt_listeners_first,
    google_http_error,
    last_view,
    view_text,
)

pytestmark = pytest.mark.integration

TENANTS = {WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT}
INCIDENT_ID = "inc-legacy"
OTHER_CHANNEL_ID = "C0GENERAL"
RETRO_CALENDAR_ID = "retro@group.calendar.google.com"
ALICE, BOB, BOT = "U0ALICE", "U0BOB", "U0SRE"
PEOPLE = {
    USER_ID: SeededAccount("ivy@cds-snc.ca"),
    ALICE: SeededAccount("alice@cds-snc.ca"),
    BOB: SeededAccount("bob@cds-snc.ca"),
    BOT: SeededAccount("sre-bot@cds-snc.ca", human=False),
}


@dataclass
class RetroSurface:
    """The incident surface with the postmortem plugin registered, read back in domain terms."""

    surface: IncidentSurface
    records: InMemoryRecordStore
    conversations: InMemoryIncidentConversation

    @property
    def slack(self) -> Any:
        return self.surface.slack

    @property
    def calendar(self) -> Any:
        return self.surface.google.calendar

    def channel_posts(self) -> list[str]:
        return list(self.conversations.posts_in(slack_conversation(CHANNEL_ID)))

    def stored_meeting_url(self) -> str | None:
        """The meeting link on the incident's record, as ``/sre incident show`` reads it."""
        found = asyncio.run(record_incident_store(self.records, tenants=TENANTS).get(INCIDENT_ID))
        assert found.data is not None
        meeting = found.data.postmortem_meeting
        return meeting.url if meeting is not None else None


@pytest.fixture
def surface(incident_surface: IncidentSurface, monkeypatch: pytest.MonkeyPatch) -> Iterator[RetroSurface]:
    """The channel's legacy incident on the record store; Alice, Bob and the bot are members; every calendar is free."""
    records = InMemoryRecordStore()
    seed_legacy_incident(records, CHANNEL_ID, incident_id=INCIDENT_ID, report_url=REPORT_URL)
    conversations = InMemoryIncidentConversation(
        tenant=SLACK_TENANT,
        open_ids=(CHANNEL_ID, OTHER_CHANNEL_ID),
        members={CHANNEL_ID: (ALICE, BOB, BOT)},
        people=PEOPLE,
    )
    monkeypatch.setattr(providers, "incident_conversation", lambda: conversations)
    monkeypatch.setattr(providers, "attendee_directory", lambda: ConversationAttendeeDirectory(conversations))
    monkeypatch.setattr(providers, "holiday_calendar", InMemoryHolidayCalendar)
    monkeypatch.setattr(providers, "meeting_scheduler", lambda: build_meeting_scheduler(RETRO_CALENDAR_ID))

    incident_surface.provider.set_scope_opener(incident_scopes(records, tenants=TENANTS))
    plugin.register_slack_commands(registrar=incident_surface.provider)
    attach_rebuilt_listeners_first(incident_surface)
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield RetroSurface(incident_surface, records, conversations)
    reset_translation_service()


def open_retro_view(surface: RetroSurface, text: str = "incident schedule retro") -> dict[str, Any]:
    """Run ``/sre <text>`` in the incident channel and return the view it opened."""
    surface.surface.sre(text)
    return last_view(surface.slack.client)


def picker(view: dict[str, Any], label: str) -> dict[str, Any]:
    """The input block whose label starts with ``label`` (Must attend or Invite)."""
    return next(block for block in view["blocks"] if block.get("type") == "input" and block["label"]["text"].startswith(label))


def days_input(view: dict[str, Any]) -> dict[str, Any]:
    return next(block for block in view["blocks"] if block.get("type") == "input" and block["element"]["type"] == "number_input")


def view_state(view: dict[str, Any], required: list[str], optional: list[str], days: str) -> dict[str, Any]:
    """The state Slack sends with the view: both pickers and the number of days."""
    must, invite, start = picker(view, "Must attend"), picker(view, "Invite"), days_input(view)
    return {
        "values": {
            must["block_id"]: {must["element"]["action_id"]: {"type": "multi_users_select", "selected_users": required}},
            invite["block_id"]: {invite["element"]["action_id"]: {"type": "multi_users_select", "selected_users": optional}},
            start["block_id"]: {start["element"]["action_id"]: {"type": "number_input", "value": days}},
        }
    }


def select_attendees(surface: RetroSurface, view: dict[str, Any], required: list[str], optional: list[str]) -> Any:
    """Change the Invite picker in the open view, as Slack sends the dispatched block action."""
    invite = picker(view, "Invite")["element"]
    return surface.slack.interaction(
        {
            "type": "block_actions",
            "user": {"id": USER_ID},
            "trigger_id": "trigger-select",
            "actions": [{"type": invite["type"], "action_id": invite["action_id"], "selected_users": optional}],
            "view": {
                "id": VIEW_ID,
                "hash": "hash-1",
                "type": "modal",
                "callback_id": view["callback_id"],
                "private_metadata": view["private_metadata"],
                "blocks": view["blocks"],
                "state": view_state(view, required, optional, days_input(view)["element"]["initial_value"]),
            },
        }
    )


def submit(surface: RetroSurface, view: dict[str, Any], days: str, required: list[str], optional: list[str]) -> Any:
    """Submit the view with a delay in days and the attendees picked."""
    return surface.slack.interaction(
        {
            "type": "view_submission",
            "user": {"id": USER_ID},
            "trigger_id": "trigger-submit",
            "view": {
                "id": VIEW_ID,
                "type": "modal",
                "callback_id": view["callback_id"],
                "private_metadata": view["private_metadata"],
                "blocks": view["blocks"],
                "state": view_state(view, required, optional, days),
            },
        }
    )


def view_updates(surface: RetroSurface) -> list[dict[str, Any]]:
    return surface.slack.client.calls_to("views_update")


def context_text(view: dict[str, Any]) -> str:
    """The context lines of a view (the preview's warnings, the outcome's notes)."""
    return "\n".join(
        element["text"] for block in view["blocks"] if block.get("type") == "context" for element in block["elements"]
    )


@pytest.mark.parametrize("text", ["incident schedule retro", "incident schedule"])
def test_schedule_command_opens_the_retro_view_with_the_channel_members_to_invite(surface: RetroSurface, text: str) -> None:
    """``/sre incident schedule`` (retro is the default) opens the view with every member but the bot to pick from."""
    view = open_retro_view(surface, text)

    assert surface.slack.client.calls_to("views_open")[0]["trigger_id"] == TRIGGER_ID
    # NC4 (kind b, decisions/languages.md): the title is the catalogue's, in the invoker's language.
    assert view["title"]["text"] == "Schedule retro 🗓️"
    # NC9 and NC12 (kind b): two user pickers prefilled from the record (no role holder on this
    # legacy incident, so the invoker must attend) and the channel's human members invited.
    assert picker(view, "Must attend")["element"]["initial_users"] == [USER_ID]
    assert picker(view, "Invite")["element"]["initial_users"] == [ALICE, BOB]


def test_schedule_command_outside_an_incident_channel_says_so_and_opens_nothing(surface: RetroSurface) -> None:
    """In a channel with no incident, the invoker is told privately and no view opens."""
    surface.slack.command("sre", "incident schedule retro", channel_id=OTHER_CHANNEL_ID, channel_name="general")

    assert surface.slack.client.calls_to("views_open") == []
    # NC2 (kind b, decisions/incident-management.md command check): the record decides, and the
    # answer is private and in the invoker's language instead of a channel post.
    assert surface.slack.client.calls_to("chat_postMessage") == []
    assert [message["text"] for message in surface.slack.responses] == [
        "This channel is not an incident channel, so it has no retro to schedule."
    ]


def test_inviting_someone_with_a_fully_booked_calendar_warns_in_the_view(surface: RetroSurface) -> None:
    """Picking attendees checks their calendars; one busy over the whole search is named in a warning."""
    view = open_retro_view(surface)
    surface.calendar.fully_busy = {"bob@cds-snc.ca"}

    response = select_attendees(surface, view, [USER_ID], [ALICE, BOB])

    assert response.status == 200
    update = view_updates(surface)[-1]
    assert update["view_id"] == VIEW_ID
    # NC9 (kind b): the preview names who is busy for the whole search.
    assert "Busy for the whole search" in context_text(update["view"])
    assert f"<@{BOB}>" in context_text(update["view"])
    assert f"<@{ALICE}>" not in context_text(update["view"])
    assert sorted(item["id"] for item in surface.calendar.queries[-1]["items"]) == [
        "alice@cds-snc.ca",
        "bob@cds-snc.ca",
        "ivy@cds-snc.ca",
    ]


def test_clearing_the_attendees_redraws_the_view_without_a_warning(surface: RetroSurface) -> None:
    """An empty selection redraws the view with no calendar lookup."""
    view = open_retro_view(surface)

    select_attendees(surface, view, [], [])

    update = view_updates(surface)[-1]
    assert "Busy" not in context_text(update["view"])
    # NC9 (kind b): the redrawn view keeps what the person entered: nobody picked.
    assert "initial_users" not in picker(update["view"], "Invite")["element"]
    assert surface.calendar.queries == []


def test_submitting_books_one_retro_event_with_the_selected_attendees(surface: RetroSurface) -> None:
    """Submitting books the first free 30-minute weekday slot after the delay and announces it in the channel."""
    view = open_retro_view(surface)
    zone = ZoneInfo(IncidentCoreSettings().time_zone)
    earliest = datetime.now(zone).date() + timedelta(days=3)

    response = submit(surface, view, "3", [ALICE], [BOB])

    assert response.status == 200
    [event] = surface.calendar.events
    body = event["body"]
    assert event["calendarId"] == RETRO_CALENDAR_ID
    # NC4 (kind b, decisions/languages.md): the summary is the record's title with the label in
    # the instance languages (was "Retro <channel name>").
    assert body["summary"] == f"Retro / Rétro — Incident {INCIDENT_ID}"
    assert [attendee["email"] for attendee in body["attendees"]] == ["alice@cds-snc.ca", "bob@cds-snc.ca"]
    # The incident's report document is attached, identified by its document id.
    assert f"/document/d/{REPORT_DOCUMENT_ID}" in body["attachments"][0]["fileUrl"]
    start = datetime.fromisoformat(body["start"]["dateTime"])
    end = datetime.fromisoformat(body["end"]["dateTime"])
    assert end - start == timedelta(minutes=30)
    assert start.weekday() < 5
    # NC7 (kind a): the delay counts days from today's date in the [incident_core] time zone (legacy
    # counted from the UTC date, a day later each evening after 00:00 UTC).
    assert start.astimezone(zone).date() >= earliest
    # NC4 (kind b): the channel notice is in the instance languages and carries the link.
    [announcement] = surface.channel_posts()
    assert announcement.startswith("The retro is scheduled for ")
    assert EVENT_LINK in announcement
    # NC14 (kind b): the outcome view shows the meeting link, no confirm_click button.
    done = view_updates(surface)[-1]
    assert done["view_id"] == VIEW_ID
    assert "The retro is booked for " in view_text(done["view"])
    assert EVENT_LINK in view_text(done["view"])
    # NC3 (kind b): the reference is stored on an end-state record only; this legacy record is
    # not upgraded yet, so the booking stands without it and the next schedule writes it again.
    assert surface.stored_meeting_url() is None
    # NC5 (kind b): one minimal Sentinel event per booked meeting.
    assert [sent["event"] for sent in surface.slack.sentinel_events] == ["incident_retro_scheduled"]


def test_submitting_again_before_the_reference_is_stored_shows_the_meeting_and_announces_nothing_more(
    surface: RetroSurface,
) -> None:
    """A second submission on a record that cannot keep the reference books, posts and sends nothing more."""
    view = open_retro_view(surface)
    submit(surface, view, "3", [ALICE], [BOB])

    response = submit(surface, view, "3", [ALICE], [BOB])

    assert response.status == 200
    # NC3 (kind b): the second submission replays the booking key, so the calendar keeps one
    # event, and the outcome view shows that meeting.
    assert len(surface.calendar.events) == 1
    shown = view_text(view_updates(surface)[-1]["view"])
    assert "This incident's retro is already scheduled for " in shown
    assert EVENT_LINK in shown
    assert surface.stored_meeting_url() is None
    # NC5 (kind b): one channel notice and one Sentinel event per booked meeting, not per submission.
    assert len(surface.channel_posts()) == 1
    assert [sent["event"] for sent in surface.slack.sentinel_events] == ["incident_retro_scheduled"]


def test_submitting_when_every_attendee_is_booked_shows_the_no_free_time_view(surface: RetroSurface) -> None:
    """With no free slot in the search window, nothing is booked and the view says so."""
    view = open_retro_view(surface)
    surface.calendar.fully_busy = {"alice@cds-snc.ca"}

    submit(surface, view, "3", [ALICE], [])

    assert surface.calendar.events == []
    # NC9 (kind b): the outcome names the person who must attend and is busy for the whole search.
    shown = view_text(view_updates(surface)[-1]["view"])
    assert "busy for the whole search, so no meeting was booked" in shown
    assert f"<@{ALICE}>" in shown
    assert surface.channel_posts() == []


def test_submitting_when_the_calendar_refuses_the_event_shows_that_it_failed(surface: RetroSurface) -> None:
    """A refused booking replaces the working view with the failure, and the channel hears nothing."""
    view = open_retro_view(surface)
    surface.calendar.insert_error = google_http_error(403, "Calendar access denied")

    submit(surface, view, "3", [ALICE], [])

    assert surface.calendar.events == []
    # NC1 (kind a): the legacy modal stayed on its loading view forever.
    assert "The retro could not be scheduled" in view_text(view_updates(surface)[-1]["view"])
    assert surface.channel_posts() == []
    assert surface.stored_meeting_url() is None
