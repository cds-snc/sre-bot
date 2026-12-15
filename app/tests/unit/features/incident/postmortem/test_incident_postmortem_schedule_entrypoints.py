"""The postmortem schedule flow's Slack entry points: the command, the nudge button, the previews and the submission.

The handlers run over a scope opener resolving an in-memory record store with one
end-state incident bound to the channel (its commander U0IC; Slack and Google
configured). The postmortem providers return the core in-memory conversation (four
members, one a bot), meeting scheduler and calendar availability, and the postmortem
in-memory holiday calendar, attendee directory and event sink. Views are read from the
fake reply's recorded calls and the submission's ack; wording comes from the real
catalogues the directory's conftest loads. Assertions read what the person sees (the
views and private lines), what was booked and what the record holds.

Authorization: none beyond the command check (the channel's incident): any channel
member may book when the incident has no meeting, or one deleted outside the bot. Once
a meeting is upcoming, the command and the nudge button show it with Reschedule and
Cancel buttons; only its role holders (here the commander, U0IC) may reschedule, cancel
or book a follow-up once it has ended, checked when the view opens and again when the
change is made. Cancel replaces the scheduled view (``VROOT``) with its outcome.
The reschedule view is pushed over the scheduled view (root ``VROOT``, pushed
``VPUSH``); its submission updates the pushed view with the outcome and the root view
with the meeting as it now stands.
"""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from structlog.testing import capture_logs

from contracts.operations.result import OperationResult
from contracts.slack.models import CommandPayload
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import SCHEDULE_POSTMORTEM_ACTION_ID
from features.incident.core.adapters.in_memory import (
    InMemoryCalendarAvailability,
    InMemoryIncidentConversation,
    InMemoryMeetingScheduler,
    SeededAccount,
)
from features.incident.core.api import BusyInterval, Incident
from features.incident.postmortem import providers
from features.incident.postmortem.adapters.in_memory import (
    InMemoryAttendeeDirectory,
    InMemoryHolidayCalendar,
    InMemoryPostmortemEventSink,
)
from features.incident.postmortem.entrypoints import slack
from features.incident.postmortem.entrypoints.slack import (
    LEGACY_SCHEDULE_VALUES,
    SCHEDULE_ATTACHMENT_ID,
    handle_cancel_press,
    handle_preview,
    handle_reschedule_press,
    handle_reschedule_submission,
    handle_schedule_command,
    handle_schedule_press,
    handle_schedule_submission,
    register,
)
from features.incident.postmortem.entrypoints.slack_views import (
    CANCEL_ACTION_ID,
    OPTIONAL_ACTION_ID,
    OPTIONAL_BLOCK_ID,
    PICK_ACTION_ID,
    PICK_BLOCK_ID,
    REPLACE_ACTION_ID,
    REPLACE_BLOCK_ID,
    REPLACE_VALUE,
    REQUIRED_ACTION_ID,
    REQUIRED_BLOCK_ID,
    RESCHEDULE_ACTION_ID,
    RESCHEDULE_CALLBACK_ID,
    RESCHEDULE_OPTIONAL_ACTION_ID,
    RESCHEDULE_OPTIONAL_BLOCK_ID,
    RESCHEDULE_REQUIRED_ACTION_ID,
    RESCHEDULE_REQUIRED_BLOCK_ID,
    RESCHEDULE_START_AFTER_ACTION_ID,
    RESCHEDULE_START_AFTER_BLOCK_ID,
    SCHEDULE_CALLBACK_ID,
    SCHEDULED_CALLBACK_ID,
    START_AFTER_ACTION_ID,
    START_AFTER_BLOCK_ID,
    read_meeting_version,
    view_metadata,
)
from features.incident.postmortem.settings import get_incident_postmortem_settings
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import (
    GOOGLE_TENANT,
    SLACK_TENANT,
    binding_on,
    declared_incident,
    incident_scopes,
    record_incident_store,
    slack_conversation,
)
from tests.factories.slack import FakeSlackRegistrar, FakeSlackReply

pytestmark = pytest.mark.unit

CHANNEL_ID = "C0INCIDENT"
USER_ID = "U0ASKER"
TENANTS = {WorkplaceSystem.SLACK: SLACK_TENANT, WorkplaceSystem.GOOGLE: GOOGLE_TENANT}
EMAILS: dict[str, str | None] = {"U0IC": "ic@example.org", "U0OPS": "ops@example.org", "U0BO": "bo@example.org"}
WHOLE_SEARCH = BusyInterval(start=datetime(2020, 1, 1, tzinfo=UTC), end=datetime(2100, 1, 1, tzinfo=UTC))


class _Surface:
    """The records, the fakes behind the postmortem providers and the reply sender."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, busy: dict[str, list[BusyInterval]] | None = None) -> None:
        self.records = InMemoryRecordStore()
        store = record_incident_store(self.records, tenants=TENANTS)
        incident = replace(declared_incident("INC1"), title="Checkout outage", incident_commander="U0IC")
        asyncio.run(store.create(incident))
        asyncio.run(store.attach_conversation("INC1", binding_on(CHANNEL_ID, "INC1")))
        self.conversations = InMemoryIncidentConversation(
            tenant=SLACK_TENANT,
            open_ids=(CHANNEL_ID,),
            members={CHANNEL_ID: ("U0IC", "U0OPS", "U0BO", "U0BOT")},
            people={
                "U0IC": SeededAccount("ic@example.org"),
                "U0OPS": SeededAccount("ops@example.org"),
                "U0BO": SeededAccount("bo@example.org"),
                "U0BOT": SeededAccount(None, human=False),
            },
        )
        self.scheduler = InMemoryMeetingScheduler()
        self.availability = InMemoryCalendarAvailability(busy=busy)
        self.events = InMemoryPostmortemEventSink()
        self.reply = FakeSlackReply()
        self.scopes = incident_scopes(self.records, tenants=TENANTS)
        monkeypatch.setattr(providers, "incident_conversation", lambda: self.conversations)
        monkeypatch.setattr(providers, "meeting_scheduler", lambda: self.scheduler)
        monkeypatch.setattr(providers, "calendar_availability", lambda: self.availability)
        monkeypatch.setattr(providers, "holiday_calendar", InMemoryHolidayCalendar)
        monkeypatch.setattr(providers, "attendee_directory", lambda: InMemoryAttendeeDirectory(EMAILS))
        monkeypatch.setattr(providers, "event_sink", lambda: self.events)

    def command(
        self,
        text: str = "",
        *,
        locale: str = "en-US",
        channel_id: str = CHANNEL_ID,
        trigger_id: str = "T0",
        user_id: str = USER_ID,
    ) -> Any:
        metadata = {"trigger_id": trigger_id} if trigger_id else {}
        payload = CommandPayload(
            text=text, user_id=user_id, channel_id=channel_id, user_locale=locale, platform_metadata=metadata
        )
        return handle_schedule_command(payload, self.reply, self.scopes)

    def press(self, body: dict[str, Any]) -> list[str]:
        acks: list[str] = []
        handle_schedule_press(lambda **_: acks.append("ack"), body, self.reply, self.scopes)
        return acks

    def opened(self) -> dict[str, Any]:
        [call] = self.reply.calls_to("open_view")
        view: dict[str, Any] = call["view"]
        return view

    def preview(self, view: dict[str, Any], *, required: list[str], optional: list[str], days: str = "1") -> list[str]:
        acks: list[str] = []
        body = {
            "type": "block_actions",
            "user": {"id": USER_ID},
            "view": {
                "id": "V0",
                "hash": "h1",
                "private_metadata": view["private_metadata"],
                "state": _state(required, optional, days),
                "blocks": view["blocks"],
            },
            "actions": [{"action_id": REQUIRED_ACTION_ID, "type": "multi_users_select"}],
        }
        handle_preview(lambda **_: acks.append("ack"), body, self.reply, self.scopes)
        return acks

    def submit(
        self, view: dict[str, Any], *, required: list[str], optional: list[str], days: str = "1", user_id: str = USER_ID
    ) -> list[dict[str, Any]]:
        """Submit the schedule view; return the ack calls' keyword arguments."""
        acks: list[dict[str, Any]] = []
        body = {
            "user": {"id": user_id},
            "view": {
                "id": "V0",
                "callback_id": SCHEDULE_CALLBACK_ID,
                "private_metadata": view["private_metadata"],
                "state": _state(required, optional, days),
            },
        }
        handle_schedule_submission(lambda **kwargs: acks.append(kwargs), body, self.reply, self.scopes)
        return acks

    def book(self) -> None:
        """Book the first meeting through the schedule view, as a person would."""
        self.command()
        self.submit(self.opened(), required=["U0IC"], optional=["U0BO"])
        self.reply.calls.clear()

    def press_reschedule(
        self, user_id: str = "U0IC", languages: tuple[str, ...] = ("en-US",), *, version: str | None = None
    ) -> list[str]:
        acks: list[str] = []
        body = {
            "type": "block_actions",
            "trigger_id": "T0RESCHEDULE",
            "user": {"id": user_id},
            "view": {"id": "VROOT", "private_metadata": _metadata(languages, version)},
            "actions": [{"action_id": RESCHEDULE_ACTION_ID}],
        }
        handle_reschedule_press(lambda **_: acks.append("ack"), body, self.reply, self.scopes)
        return acks

    def press_cancel(
        self,
        user_id: str = "U0IC",
        *,
        meeting_id: str | None = None,
        languages: tuple[str, ...] = ("en-US",),
        version: str | None = None,
    ) -> list[str]:
        """Confirm the scheduled view's Cancel button, which carries the meeting it was shown for."""
        acks: list[str] = []
        body = {
            "type": "block_actions",
            "user": {"id": user_id},
            "view": {"id": "VROOT", "private_metadata": _metadata(languages, version)},
            "actions": [{"action_id": CANCEL_ACTION_ID, "value": meeting_id or self.meeting().id}],
        }
        handle_cancel_press(lambda **_: acks.append("ack"), body, self.reply, self.scopes)
        return acks

    def root_views(self) -> list[dict[str, Any]]:
        """Every view the scheduled view was replaced with, in order."""
        return [call["view"] for call in self.reply.calls_to("update_view") if call["view_id"] == "VROOT"]

    def pushed(self) -> dict[str, Any]:
        [call] = self.reply.calls_to("push_view")
        assert call["trigger_id"] == "T0RESCHEDULE"
        view: dict[str, Any] = call["view"]
        return view

    def submit_reschedule(
        self,
        *,
        user_id: str = "U0IC",
        picked: datetime | None = None,
        replace_with: tuple[list[str], list[str]] | None = None,
        days: str = "1",
        version: str | None = None,
    ) -> list[dict[str, Any]]:
        """Submit the pushed reschedule view, recording ``version`` as the meeting version it was opened on; return the ack calls' keyword arguments."""
        values: dict[str, Any] = {
            PICK_BLOCK_ID: {
                PICK_ACTION_ID: {"type": "datetimepicker", "selected_date_time": int(picked.timestamp()) if picked else None}
            },
            RESCHEDULE_START_AFTER_BLOCK_ID: {RESCHEDULE_START_AFTER_ACTION_ID: {"type": "number_input", "value": days}},
            REPLACE_BLOCK_ID: {
                REPLACE_ACTION_ID: {"type": "checkboxes", "selected_options": [{"value": REPLACE_VALUE}] if replace_with else []}
            },
            RESCHEDULE_REQUIRED_BLOCK_ID: {
                RESCHEDULE_REQUIRED_ACTION_ID: {
                    "type": "multi_users_select",
                    "selected_users": replace_with[0] if replace_with else ["U0IC"],
                }
            },
            RESCHEDULE_OPTIONAL_BLOCK_ID: {
                RESCHEDULE_OPTIONAL_ACTION_ID: {
                    "type": "multi_users_select",
                    "selected_users": replace_with[1] if replace_with else [],
                }
            },
        }
        acks: list[dict[str, Any]] = []
        body = {
            "user": {"id": user_id},
            "view": {
                "id": "VPUSH",
                "root_view_id": "VROOT",
                "callback_id": RESCHEDULE_CALLBACK_ID,
                "private_metadata": _metadata(("en-US",), version),
                "state": {"values": values},
            },
        }
        handle_reschedule_submission(lambda **kwargs: acks.append(kwargs), body, self.reply, self.scopes)
        return acks

    def updated_view(self, view_id: str) -> dict[str, Any]:
        [call] = [call for call in self.reply.calls_to("update_view") if call["view_id"] == view_id]
        view: dict[str, Any] = call["view"]
        return view

    def meeting(self) -> Any:
        [meeting] = self.scheduler.meetings.values()
        return meeting

    def updated(self) -> dict[str, Any]:
        call = self.reply.calls_to("update_view")[-1]
        assert call["view_id"] == "V0"
        view: dict[str, Any] = call["view"]
        return view

    def stored(self) -> Incident:
        found = asyncio.run(record_incident_store(self.records, tenants=TENANTS).get("INC1"))
        assert found.data is not None
        return found.data

    def private_lines(self) -> list[str]:
        return [call["text"] for call in self.reply.calls_to("post_ephemeral")]


@pytest.fixture
def surface(monkeypatch: pytest.MonkeyPatch) -> _Surface:
    return _Surface(monkeypatch)


def _metadata(languages: tuple[str, ...], version: str | None) -> str:
    """A postmortem view's private metadata, with the meeting version it was opened on when given."""
    return view_metadata(CHANNEL_ID, languages, version)


def _state(required: list[str], optional: list[str], days: str) -> dict[str, Any]:
    return {
        "values": {
            REQUIRED_BLOCK_ID: {REQUIRED_ACTION_ID: {"type": "multi_users_select", "selected_users": required}},
            OPTIONAL_BLOCK_ID: {OPTIONAL_ACTION_ID: {"type": "multi_users_select", "selected_users": optional}},
            START_AFTER_BLOCK_ID: {START_AFTER_ACTION_ID: {"type": "number_input", "value": days}},
        }
    }


def _press_body(**extra: Any) -> dict[str, Any]:
    return {
        "type": "block_actions",
        "trigger_id": "T0CLICK",
        "user": {"id": USER_ID},
        "channel": {"id": CHANNEL_ID},
        "actions": [{"action_id": SCHEDULE_POSTMORTEM_ACTION_ID, "value": "schedule_retro"}],
        **extra,
    }


def _text(view: dict[str, Any]) -> str:
    lines = []
    for block in view["blocks"]:
        lines.append(block.get("text", {}).get("text", ""))
        lines.extend(element["text"] for element in block.get("elements", []) if isinstance(element.get("text"), str))
    return "\n".join(lines)


def _picker(view: dict[str, Any], block_id: str) -> dict[str, Any]:
    [block] = [block for block in view["blocks"] if block.get("block_id") == block_id]
    element: dict[str, Any] = block["element"]
    return element


def _languages(view: dict[str, Any]) -> list[str]:
    languages: list[str] = json.loads(view["private_metadata"])["languages"]
    return languages


# Registration


def test_register_claims_the_command_the_previews_the_submissions_and_the_buttons() -> None:
    registrar = FakeSlackRegistrar()

    register(registrar, incident_scopes())

    [command] = registrar.commands
    assert (command["command"], command["parent"]) == ("schedule", "sre.incident")
    assert set(registrar.block_actions) == {
        REQUIRED_ACTION_ID,
        OPTIONAL_ACTION_ID,
        START_AFTER_ACTION_ID,
        SCHEDULE_POSTMORTEM_ACTION_ID,
        RESCHEDULE_ACTION_ID,
        CANCEL_ACTION_ID,
    }
    assert set(registrar.view_submissions) == {SCHEDULE_CALLBACK_ID, RESCHEDULE_CALLBACK_ID}
    assert list(registrar.attachment_actions) == [SCHEDULE_ATTACHMENT_ID]
    assert LEGACY_SCHEDULE_VALUES == {"archive_channel": ("schedule_retro",)}
    assert registrar.legacy_callback_values == {("archive_channel", "schedule_retro"): SCHEDULE_ATTACHMENT_ID}
    ids = [*registrar.block_actions, *registrar.view_submissions, *registrar.attachment_actions]
    assert all(name.startswith("incident.postmortem.") for name in ids)


# The command


@pytest.mark.parametrize("text", ["", "retro", "Retro"])
def test_the_command_opens_the_view_with_the_role_holders_required_and_the_other_people_invited(
    surface: _Surface, text: str
) -> None:
    response = surface.command(text)

    assert (response.message, response.ephemeral) == ("", True)
    view = surface.opened()
    assert surface.reply.calls_to("open_view")[0]["trigger_id"] == "T0"
    assert view["callback_id"] == SCHEDULE_CALLBACK_ID
    assert _picker(view, REQUIRED_BLOCK_ID)["initial_users"] == ["U0IC"]
    assert _picker(view, OPTIONAL_BLOCK_ID)["initial_users"] == ["U0OPS", "U0BO"]
    assert _languages(view) == ["en-US"]


def test_the_two_pickers_and_the_start_offset_send_their_changes_for_a_preview(surface: _Surface) -> None:
    surface.command()

    view = surface.opened()
    inputs = {block["block_id"]: block for block in view["blocks"] if block["type"] == "input"}
    assert all(
        inputs[block_id].get("dispatch_action") is True
        for block_id in (REQUIRED_BLOCK_ID, OPTIONAL_BLOCK_ID, START_AFTER_BLOCK_ID)
    )


def test_the_command_view_is_in_the_invokers_language(surface: _Surface) -> None:
    surface.command(locale="fr-FR")

    view = surface.opened()
    assert _languages(view) == ["fr-FR"]
    assert view["submit"]["text"] == "Planifier"


def test_an_unknown_word_after_the_command_says_how_to_use_it_and_opens_nothing(surface: _Surface) -> None:
    response = surface.command("meeting")

    assert surface.reply.calls_to("open_view") == []
    assert response.ephemeral is True
    assert "/sre incident schedule" in response.message


def test_the_command_outside_an_incident_channel_says_so_and_opens_nothing(surface: _Surface) -> None:
    response = surface.command(channel_id="C0ELSEWHERE")

    assert surface.reply.calls_to("open_view") == []
    assert response.message == "This channel is not an incident channel, so it has no retro to schedule."


def test_a_view_that_does_not_open_is_said_privately(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = _Surface(monkeypatch)
    surface.reply = FakeSlackReply(OperationResult.transient_error("slack down", "SLACK_DOWN"))

    response = surface.command()

    assert response.message == "The schedule window could not open. Please try again."


# The nudge button


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {
            "type": "interactive_message",
            "callback_id": "archive_channel",
            "actions": [{"name": "schedule_retro", "value": "schedule_retro"}],
        },
    ],
    ids=["block_action", "legacy_attachment"],
)
def test_the_nudge_button_acks_and_opens_the_view_in_the_instance_languages(surface: _Surface, extra: dict[str, Any]) -> None:
    acks = surface.press(_press_body(**extra))

    assert acks == ["ack"]
    assert surface.reply.calls_to("open_view")[0]["trigger_id"] == "T0CLICK"
    assert _languages(surface.opened()) == ["en-US", "fr-FR"]


def test_the_nudge_button_outside_an_incident_says_so_privately_in_the_instance_languages(surface: _Surface) -> None:
    surface.press(_press_body(channel={"id": "C0ELSEWHERE"}))

    assert surface.reply.calls_to("open_view") == []
    [line] = surface.private_lines()
    english, french = line.split("\n")
    assert english == "This channel is not an incident channel, so it has no retro to schedule."
    assert french.startswith("Ce canal")


# The preview


def test_a_preview_names_who_is_busy_for_the_whole_search(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = _Surface(monkeypatch, busy={"bo@example.org": [WHOLE_SEARCH]})
    surface.command()

    acks = surface.preview(surface.opened(), required=["U0IC"], optional=["U0BO"], days="2")

    assert acks == ["ack"]
    call = surface.reply.calls_to("update_view")[-1]
    assert call["hash"] == "h1"
    view = surface.updated()
    assert "Busy for the whole search: <@U0BO>" in _text(view)
    assert _picker(view, OPTIONAL_BLOCK_ID)["initial_users"] == ["U0BO"]
    assert _picker(view, START_AFTER_BLOCK_ID)["initial_value"] == "2"


def test_a_preview_that_cannot_read_the_calendars_keeps_the_view_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = _Surface(monkeypatch)
    surface.availability.fail_with = OperationResult.transient_error("calendar down", "GOOGLE_UNAVAILABLE")
    surface.command()

    surface.preview(surface.opened(), required=["U0IC"], optional=[])

    view = surface.updated()
    assert view["callback_id"] == SCHEDULE_CALLBACK_ID
    assert "Calendars could not be read for this preview" in _text(view)


# The submission


def test_submitting_shows_the_working_view_then_the_booked_meeting_and_stores_it(surface: _Surface) -> None:
    surface.command()

    acks = surface.submit(surface.opened(), required=["U0IC"], optional=["U0BO"])

    [ack] = acks
    assert ack["response_action"] == "update"
    assert "Looking for a time that works" in _text(ack["view"])
    assert "The retro is booked for" in _text(surface.updated())
    [request] = surface.scheduler.requests
    assert set(request.attendees) == {"ic@example.org", "bo@example.org"}
    stored = surface.stored().postmortem_meeting
    assert stored is not None
    assert stored.url is not None and stored.url in _text(surface.updated())
    [event] = surface.events.sent
    assert (event.incident_id, event.user_id) == ("INC1", USER_ID)


def test_a_second_submission_shows_the_meeting_already_booked(surface: _Surface) -> None:
    surface.command()
    surface.submit(surface.opened(), required=["U0IC"], optional=[])

    surface.submit(surface.opened(), required=["U0IC"], optional=[])

    assert "already scheduled for" in _text(surface.updated())
    assert len(surface.scheduler.requests) == 1


def test_a_refused_booking_replaces_the_working_view_with_a_failure(surface: _Surface) -> None:
    surface.scheduler.fail_with = OperationResult.permanent_error("refused", "GOOGLE_FORBIDDEN")
    surface.command()

    surface.submit(surface.opened(), required=["U0IC"], optional=[])

    assert _text(surface.updated()) == "The retro could not be scheduled. Please try again later."
    assert surface.stored().postmortem_meeting is None


def test_a_failure_before_the_search_starts_replaces_the_working_view_with_a_failure(
    surface: _Surface, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The working view is already shown when the submission's settings are read, so a crash there must not leave it up."""
    surface.command()
    view = surface.opened()

    def broken_policy() -> None:
        raise RuntimeError("policy unreadable")

    monkeypatch.setattr(providers, "slot_policy", broken_policy)
    with capture_logs() as events:
        acks = surface.submit(view, required=["U0IC"], optional=[])

    assert acks[0]["response_action"] == "update"
    assert _text(surface.updated()) == "The retro could not be scheduled. Please try again later."
    assert "postmortem_schedule_crashed" in [event["event"] for event in events]
    assert surface.scheduler.requests == []


def test_submitting_from_a_channel_that_lost_its_incident_says_so_in_the_view(surface: _Surface) -> None:
    view = {"private_metadata": json.dumps({"channel_id": "C0ELSEWHERE", "languages": ["en-US"]})}

    surface.submit(view, required=["U0IC"], optional=[])

    assert _text(surface.updated()) == "This channel is not an incident channel, so it has no retro to schedule."
    assert surface.scheduler.requests == []


# An upcoming meeting and its reschedule


def test_the_command_shows_an_upcoming_meeting_with_a_reschedule_button(surface: _Surface) -> None:
    surface.book()

    surface.command()

    view = surface.opened()
    assert view["callback_id"] == SCHEDULED_CALLBACK_ID
    assert "This incident's retro is scheduled for" in _text(view)
    assert "Invited: ic@example.org, bo@example.org" in _text(view)


def test_the_nudge_button_shows_an_upcoming_meeting_too(surface: _Surface) -> None:
    surface.book()

    surface.press(_press_body())

    assert surface.opened()["callback_id"] == SCHEDULED_CALLBACK_ID


def test_an_ended_meeting_opens_a_follow_up_view_for_a_role_holder(surface: _Surface) -> None:
    surface.book()
    surface.scheduler.edit_by_hand(surface.meeting().id, **_PAST)

    surface.command(user_id="U0IC")

    view = surface.opened()
    assert view["callback_id"] == SCHEDULE_CALLBACK_ID
    assert "The last retro took place Monday, May 4, 2020 at 11:00 EDT" in _text(view)


def test_an_ended_meeting_tells_a_person_without_a_role_who_may_book_a_follow_up(surface: _Surface) -> None:
    surface.book()
    surface.scheduler.edit_by_hand(surface.meeting().id, **_PAST)

    response = surface.command()
    surface.press(_press_body())

    expected = (
        "This incident's retro has already taken place. Only the incident commander, operations lead or postmortem owner can "
        "book a follow-up, or the person who declared the incident when nobody holds those roles."
    )
    assert response.message == expected
    assert expected in surface.private_lines()[0]
    assert surface.reply.calls_to("open_view") == []


def test_a_follow_up_is_booked_by_a_role_holder_and_the_ended_meeting_stays(surface: _Surface) -> None:
    surface.book()
    ended_id = surface.meeting().id
    surface.scheduler.edit_by_hand(ended_id, **_PAST)
    surface.command(user_id="U0IC")

    surface.submit(surface.opened(), required=["U0IC"], optional=[], user_id="U0IC")

    assert "The retro is booked for" in _text(surface.updated())
    stored = surface.stored().postmortem_meeting
    assert stored is not None and stored.vendor_id != ended_id
    assert ended_id in surface.scheduler.meetings


def test_a_follow_up_submitted_without_a_role_is_refused_in_the_view(surface: _Surface) -> None:
    """The meeting ended while a member's schedule view was open."""
    surface.command()
    view = surface.opened()
    surface.submit(view, required=["U0IC"], optional=[])
    surface.scheduler.edit_by_hand(surface.meeting().id, **_PAST)
    surface.reply.calls.clear()

    surface.submit(view, required=["U0IC"], optional=[])

    assert "Only the incident commander, operations lead or postmortem owner can book a follow-up" in _text(surface.updated())
    assert len(surface.scheduler.requests) == 1


def test_a_meeting_deleted_from_the_calendar_opens_the_schedule_view_saying_so(surface: _Surface) -> None:
    surface.book()
    asyncio.run(surface.scheduler.delete(surface.meeting().id))

    surface.command()

    view = surface.opened()
    assert view["callback_id"] == SCHEDULE_CALLBACK_ID
    assert "The previous retro was deleted from the calendar" in _text(view)


def test_a_preview_keeps_the_line_about_the_previous_meeting(surface: _Surface) -> None:
    surface.book()
    asyncio.run(surface.scheduler.delete(surface.meeting().id))
    surface.command()

    surface.preview(surface.opened(), required=["U0IC"], optional=[])

    assert "The previous retro was deleted from the calendar" in _text(surface.updated())


def test_a_first_schedule_view_says_nothing_about_a_previous_meeting(surface: _Surface) -> None:
    surface.command()

    assert "previous retro" not in _text(surface.opened())
    assert "last retro" not in _text(surface.opened())


def test_a_schedule_past_the_meeting_limit_says_so(surface: _Surface, monkeypatch: pytest.MonkeyPatch) -> None:
    limited = get_incident_postmortem_settings().model_copy(update={"max_meetings": 1})
    monkeypatch.setattr(slack, "get_incident_postmortem_settings", lambda: limited)
    surface.book()
    surface.press_cancel()
    surface.reply.calls.clear()
    surface.command()

    surface.submit(surface.opened(), required=["U0IC"], optional=[])

    assert "as many retro meetings as it can have" in _text(surface.updated())


# Cancel


def test_a_role_holder_cancels_the_meeting_and_the_next_schedule_books_a_new_one(surface: _Surface) -> None:
    surface.book()
    cancelled_id = surface.meeting().id

    acks = surface.press_cancel()

    assert acks == ["ack"]
    working, outcome = surface.root_views()
    assert "Cancelling the retro" in _text(working)
    assert "is cancelled" in _text(outcome)
    assert "not told" not in _text(outcome)
    assert outcome["title"]["text"].startswith("Cancel retro")
    assert surface.scheduler.deletions == [cancelled_id]
    assert surface.stored().postmortem_meeting is None

    surface.command()
    view = surface.opened()
    assert "previous retro" not in _text(view)
    surface.submit(view, required=["U0IC"], optional=[])
    assert "The retro is booked for" in _text(surface.updated())


def test_a_cancel_posts_one_channel_notice_in_the_shared_languages(surface: _Surface) -> None:
    surface.book()

    surface.press_cancel()

    notice = str(surface.conversations.posts_in(slack_conversation(CHANNEL_ID))[-1])
    assert "is cancelled" in notice
    assert "est annulée" in notice


def test_a_person_without_a_role_cancelling_is_told_which_roles_may(surface: _Surface) -> None:
    surface.book()

    surface.press_cancel(USER_ID, languages=("en-US", "fr-FR"))

    shown = _text(surface.root_views()[-1])
    assert "Only the incident commander, operations lead or postmortem owner can change the booked retro" in shown
    assert "Seul le commandant d'incident" in shown
    assert surface.scheduler.deletions == []


def test_cancelling_a_meeting_replaced_since_the_view_opened_deletes_nothing(surface: _Surface) -> None:
    surface.book()

    surface.press_cancel(meeting_id="another-meeting")

    assert "nothing was cancelled" in _text(surface.root_views()[-1])
    assert surface.scheduler.deletions == []


def test_cancelling_an_ended_meeting_says_so_and_points_to_a_follow_up(surface: _Surface) -> None:
    surface.book()
    surface.scheduler.edit_by_hand(surface.meeting().id, **_PAST)

    surface.press_cancel()

    shown = _text(surface.root_views()[-1])
    assert _ENDED_TEXT in shown
    assert "/sre incident schedule" in shown
    assert surface.scheduler.deletions == []


@pytest.mark.parametrize("crash", [False, True])
def test_a_cancel_that_fails_ends_on_the_failure_never_on_the_working_view(
    surface: _Surface, monkeypatch: pytest.MonkeyPatch, crash: bool
) -> None:
    surface.book()
    if crash:

        async def broken(meeting_id: str, *, if_version: str | None = None) -> OperationResult[None]:
            raise RuntimeError("calendar client broke")

        monkeypatch.setattr(surface.scheduler, "delete", broken)
    else:
        surface.scheduler.fail_on["delete"] = OperationResult.transient_error("calendar down", "503")

    with capture_logs() as events:
        surface.press_cancel()

    assert _text(surface.root_views()[-1]) == "The retro could not be cancelled. Please try again later."
    assert surface.stored().postmortem_meeting is not None
    assert ("postmortem_cancel_crashed" in [event["event"] for event in events]) is crash


def test_an_unreadable_meeting_opens_the_schedule_view_and_warns(surface: _Surface) -> None:
    surface.book()
    surface.scheduler.fail_with = OperationResult.transient_error("calendar down", "CALENDAR_DOWN")

    with capture_logs() as events:
        surface.command()

    assert surface.opened()["callback_id"] == SCHEDULE_CALLBACK_ID
    assert "postmortem_meeting_state_unreadable" in [event["event"] for event in events]


def test_a_role_holder_pressing_reschedule_gets_the_prefilled_view_pushed(surface: _Surface) -> None:
    surface.book()

    acks = surface.press_reschedule()

    assert acks == ["ack"]
    view = surface.pushed()
    assert view["callback_id"] == RESCHEDULE_CALLBACK_ID
    assert _picker(view, RESCHEDULE_REQUIRED_BLOCK_ID)["initial_users"] == ["U0IC"]
    assert _picker(view, RESCHEDULE_OPTIONAL_BLOCK_ID)["initial_users"] == ["U0OPS", "U0BO"]
    assert "removed if you replace" not in _text(view)


def test_a_person_without_a_role_pressing_reschedule_is_told_which_roles_may(surface: _Surface) -> None:
    surface.book()

    surface.press_reschedule(USER_ID, ("en-US", "fr-FR"))

    text = _text(surface.pushed())
    assert "Only the incident commander, operations lead or postmortem owner can change the booked retro" in text
    assert "Seul le commandant d'incident, responsable des opérations ou responsable du postmortem" in text


def test_a_reschedule_moves_the_meeting_shows_the_outcome_and_refreshes_the_view_beneath(surface: _Surface) -> None:
    surface.book()
    before = surface.meeting()

    acks = surface.submit_reschedule()

    [ack] = acks
    assert ack["response_action"] == "update"
    assert "The retro is moved to" in _text(surface.updated_view("VPUSH"))
    after = surface.meeting()
    assert after.start != before.start
    root = surface.updated_view("VROOT")
    assert root["callback_id"] == SCHEDULED_CALLBACK_ID
    assert after.url in _text(root)
    [(_, change)] = surface.scheduler.changes
    assert change.attendees is None
    assert surface.events.sent[-1].previous_start == before.start


def test_a_picked_time_in_the_past_is_a_field_error_and_nothing_moves(surface: _Surface) -> None:
    surface.book()

    acks = surface.submit_reschedule(picked=datetime(2020, 1, 1, tzinfo=UTC))

    assert acks == [{"response_action": "errors", "errors": {PICK_BLOCK_ID: "Pick a time in the future."}}]
    assert surface.scheduler.changes == []
    assert surface.reply.calls_to("update_view") == []


def test_a_picked_future_time_moves_the_meeting_there_unchecked(surface: _Surface) -> None:
    surface.book()
    picked = datetime(2100, 3, 2, 15, 0, tzinfo=UTC)

    surface.submit_reschedule(picked=picked)

    assert surface.meeting().start == picked
    assert "Calendars were not checked for this time." in _text(surface.updated_view("VPUSH"))


def test_replacing_the_invitees_sends_the_whole_new_list(surface: _Surface) -> None:
    surface.book()

    surface.submit_reschedule(replace_with=(["U0IC"], ["U0OPS"]))

    [(_, change)] = surface.scheduler.changes
    assert set(change.attendees or ()) == {"ic@example.org", "ops@example.org"}


def test_a_submission_by_a_person_without_a_role_is_refused_in_the_view(surface: _Surface) -> None:
    surface.book()

    surface.submit_reschedule(user_id=USER_ID)

    assert "Only the incident commander, operations lead or postmortem owner" in _text(surface.updated_view("VPUSH"))
    assert surface.scheduler.changes == []
    assert [call["view_id"] for call in surface.reply.calls_to("update_view")] == ["VPUSH"]


def test_a_meeting_changed_meanwhile_says_so_and_shows_it_as_it_now_is_beneath(
    surface: _Surface, monkeypatch: pytest.MonkeyPatch
) -> None:
    surface.book()
    moved_elsewhere = datetime(2100, 5, 4, 15, 0, tzinfo=UTC)
    original_patch = surface.scheduler.patch

    async def racing_patch(meeting_id: str, change: Any, *, if_version: str | None = None) -> Any:
        meeting = surface.scheduler.meetings[meeting_id]
        surface.scheduler.meetings[meeting_id] = replace(meeting, start=moved_elsewhere, version="edited-by-hand")
        return await original_patch(meeting_id, change, if_version=if_version)

    monkeypatch.setattr(surface.scheduler, "patch", racing_patch)

    surface.submit_reschedule()

    assert "The retro changed while you were choosing" in _text(surface.updated_view("VPUSH"))
    assert "Tuesday, May 4, 2100" in _text(surface.updated_view("VROOT"))
    assert surface.scheduler.changes == []


def test_the_scheduled_view_records_the_version_of_the_meeting_it_shows(surface: _Surface) -> None:
    surface.book()

    surface.command()

    version = surface.meeting().version
    assert version is not None
    assert read_meeting_version(surface.opened()["private_metadata"]) == version


def test_pressing_reschedule_on_the_current_version_pushes_a_view_that_records_it(surface: _Surface) -> None:
    surface.book()
    version = surface.meeting().version

    surface.press_reschedule(version=version)

    view = surface.pushed()
    assert view["callback_id"] == RESCHEDULE_CALLBACK_ID
    assert read_meeting_version(view["private_metadata"]) == version


def test_pressing_reschedule_on_a_view_of_an_older_version_pushes_the_changed_outcome_instead_of_the_pickers(
    surface: _Surface,
) -> None:
    surface.book()

    surface.press_reschedule(version="older")

    view = surface.pushed()
    assert "The retro changed while you were choosing" in _text(view)
    assert RESCHEDULE_REQUIRED_BLOCK_ID not in json.dumps(view)


def test_a_submission_from_a_view_of_an_older_version_says_the_retro_changed_and_moves_nothing(surface: _Surface) -> None:
    surface.book()
    booked_events = len(surface.events.sent)

    surface.submit_reschedule(version="older")

    assert "The retro changed while you were choosing" in _text(surface.updated_view("VPUSH"))
    assert surface.scheduler.changes == []
    assert len(surface.events.sent) == booked_events


def test_a_submission_from_a_view_of_the_current_version_moves_the_meeting(surface: _Surface) -> None:
    surface.book()

    surface.submit_reschedule(version=surface.meeting().version)

    assert len(surface.scheduler.changes) == 1


def test_the_view_beneath_after_a_reschedule_records_the_new_version_and_a_second_reschedule_from_it_moves(
    surface: _Surface,
) -> None:
    surface.book()
    surface.submit_reschedule(version=surface.meeting().version)

    refreshed = surface.updated_view("VROOT")

    new_version = surface.meeting().version
    assert read_meeting_version(refreshed["private_metadata"]) == new_version
    surface.submit_reschedule(version=read_meeting_version(refreshed["private_metadata"]))
    assert len(surface.scheduler.changes) == 2


def test_two_reschedule_views_opened_on_one_version_move_the_meeting_once(surface: _Surface) -> None:
    surface.book()
    version = surface.meeting().version
    surface.press_reschedule(version=version)
    surface.press_reschedule(version=version)
    first, second = (call["view"] for call in surface.reply.calls_to("push_view"))

    surface.submit_reschedule(version=read_meeting_version(first["private_metadata"]))
    surface.submit_reschedule(version=read_meeting_version(second["private_metadata"]))

    outcomes = [_text(call["view"]) for call in surface.reply.calls_to("update_view") if call["view_id"] == "VPUSH"]
    assert any("The retro is moved to" in text for text in outcomes)
    assert any("The retro changed while you were choosing" in text for text in outcomes)
    assert len(surface.scheduler.changes) == 1


def test_cancelling_from_a_view_of_an_older_version_deletes_nothing_and_says_the_retro_changed(surface: _Surface) -> None:
    surface.book()

    surface.press_cancel(version="older")

    assert "nothing was cancelled" in _text(surface.root_views()[-1])
    assert surface.scheduler.deletions == []


def test_cancelling_from_a_view_of_the_current_version_deletes_the_meeting(surface: _Surface) -> None:
    surface.book()

    surface.press_cancel(version=surface.meeting().version)

    assert len(surface.scheduler.deletions) == 1


def test_cancelling_from_a_view_without_a_recorded_version_deletes_at_the_version_read(surface: _Surface) -> None:
    surface.book()

    surface.press_cancel()

    assert len(surface.scheduler.deletions) == 1


_ENDED_TEXT = "This retro has already taken place, so it cannot be changed."
_MISSING_TEXT = "This retro is no longer on the calendar."
_PAST = {"start": datetime(2020, 5, 4, 15, 0, tzinfo=UTC), "end": datetime(2020, 5, 4, 16, 0, tzinfo=UTC)}


@pytest.mark.parametrize(("deleted", "expected"), [(False, _ENDED_TEXT), (True, _MISSING_TEXT)])
def test_a_meeting_changed_meanwhile_into_one_that_cannot_be_rescheduled_replaces_the_view_beneath(
    surface: _Surface, monkeypatch: pytest.MonkeyPatch, deleted: bool, expected: str
) -> None:
    """A hand edit lands just before the patch (a conflict) and leaves the meeting ended, or then deleted.

    The view beneath says what the meeting now is instead of keeping the old time and its Reschedule button.
    """
    surface.book()
    original_patch = surface.scheduler.patch

    async def racing_patch(meeting_id: str, change: Any, *, if_version: str | None = None) -> Any:
        surface.scheduler.edit_by_hand(meeting_id, **_PAST)
        conflict = await original_patch(meeting_id, change, if_version=if_version)
        if deleted:
            await surface.scheduler.delete(meeting_id)
        return conflict

    monkeypatch.setattr(surface.scheduler, "patch", racing_patch)

    surface.submit_reschedule()

    assert "The retro changed while you were choosing" in _text(surface.updated_view("VPUSH"))
    root = surface.updated_view("VROOT")
    assert root["callback_id"] != SCHEDULED_CALLBACK_ID
    assert expected in _text(root)


@pytest.mark.parametrize(("deleted", "expected"), [(False, _ENDED_TEXT), (True, _MISSING_TEXT)])
def test_a_meeting_ended_or_deleted_since_the_view_opened_replaces_the_view_beneath(
    surface: _Surface, deleted: bool, expected: str
) -> None:
    """The meeting ends or is deleted between opening the scheduled view and submitting; both views say so."""
    surface.book()
    meeting_id = surface.meeting().id
    if deleted:
        asyncio.run(surface.scheduler.delete(meeting_id))
    else:
        surface.scheduler.edit_by_hand(meeting_id, **_PAST)

    surface.submit_reschedule()

    assert expected in _text(surface.updated_view("VPUSH"))
    root = surface.updated_view("VROOT")
    assert root["callback_id"] != SCHEDULED_CALLBACK_ID
    assert expected in _text(root)


def test_a_crash_after_the_working_view_ends_on_the_failure(surface: _Surface, monkeypatch: pytest.MonkeyPatch) -> None:
    surface.book()

    def broken_policy() -> None:
        raise RuntimeError("policy unreadable")

    monkeypatch.setattr(providers, "slot_policy", broken_policy)
    with capture_logs() as events:
        surface.submit_reschedule()

    assert _text(surface.updated_view("VPUSH")) == "The retro could not be scheduled. Please try again later."
    assert "postmortem_reschedule_crashed" in [event["event"] for event in events]
    assert surface.reply.calls_to("update_view")[-1]["view_id"] == "VPUSH"


def test_a_root_view_that_cannot_be_refreshed_is_logged(surface: _Surface) -> None:
    surface.book()
    original = surface.reply.update_view

    def failing_root(*, view_id: str, view: dict[str, Any], hash: str | None = None) -> OperationResult[None]:  # noqa: A002 -- Slack's parameter name
        if view_id == "VROOT":
            return OperationResult.permanent_error("not_found", "SLACK_NOT_FOUND")
        return original(view_id=view_id, view=view, hash=hash)

    surface.reply.update_view = failing_root  # type: ignore[method-assign]
    with capture_logs() as events:
        surface.submit_reschedule()

    assert "postmortem_scheduled_view_not_refreshed" in [event["event"] for event in events]
