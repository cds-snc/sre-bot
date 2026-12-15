"""The scheduled view, the reschedule view and the outcome views of a reschedule and a cancel.

Pure builders over hand-built inputs, rendered from the EN and FR catalogues the
conftest loads. Assertions read the Block Kit dicts: the scheduled view shows the
meeting with a Reschedule and a Cancel button (confirmed in a dialog) and no submit; the reschedule view's inputs carry
their own ids (so the schedule view's preview handler never fires on them) and
dispatch nothing; each outcome reads its catalogue line; the role refusal names the
roles in each language.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from features.incident.common.vocabulary import IncidentRole
from features.incident.core.api import MeetingStatus, ScheduledMeeting
from features.incident.postmortem.domain import Attendee, NoSlotReason, SlotPolicy, SlotSearch
from features.incident.postmortem.entrypoints import slack_views
from features.incident.postmortem.entrypoints.slack_views import (
    CANCEL_ACTION_ID,
    PICK_BLOCK_ID,
    REPLACE_BLOCK_ID,
    RESCHEDULE_ACTION_ID,
    RESCHEDULE_CALLBACK_ID,
    RESCHEDULE_OPTIONAL_BLOCK_ID,
    RESCHEDULE_REQUIRED_BLOCK_ID,
    RESCHEDULE_START_AFTER_BLOCK_ID,
    SCHEDULED_CALLBACK_ID,
    build_cancel_outcome_view,
    build_error_view,
    build_reschedule_outcome_view,
    build_reschedule_view,
    build_scheduled_view,
    read_meeting_version,
    read_metadata,
    view_metadata,
)
from features.incident.postmortem.service.meeting import CancelOutcome, CancelState, RescheduleOutcome, RescheduleState
from features.incident.postmortem.settings import IncidentPostmortemSettings

pytestmark = pytest.mark.unit

START = datetime(2026, 12, 2, 18, 0, tzinfo=UTC)
MEETING = ScheduledMeeting(
    id="abc123",
    title="Retro / Rétro — Incident INC1",
    start=START,
    end=START + timedelta(minutes=30),
    status=MeetingStatus.CONFIRMED,
    url="https://calendar.example/abc123",
    video_url=None,
    attendees=("ic@example.org", "guest@example.org"),
)
ENGLISH = ("en-US",)
BOTH = ("en-US", "fr-FR")


def _policy() -> SlotPolicy:
    return IncidentPostmortemSettings().slot_policy(time_zone="America/Toronto")


def _texts(view: dict[str, Any]) -> str:
    parts = []
    for block in view["blocks"]:
        if "text" in block:
            parts.append(block["text"]["text"])
        parts += [
            element["text"] for element in block.get("elements", []) if "text" in element and isinstance(element["text"], str)
        ]
    return "\n".join(parts)


def _block(view: dict[str, Any], block_id: str) -> dict[str, Any]:
    return next(block for block in view["blocks"] if block.get("block_id") == block_id)


def _reschedule_view(languages: tuple[str, ...] = ENGLISH, calendar_only: tuple[str, ...] = ()) -> dict[str, Any]:
    return build_reschedule_view(
        languages=languages,
        channel_id="C0INC",
        meeting_version='"shown"',
        required=("U0IC", "U0OPS"),
        optional=("U0BO",),
        calendar_only=calendar_only,
        settings=IncidentPostmortemSettings(),
    )


def _outcome(outcome: RescheduleOutcome, languages: tuple[str, ...] = ENGLISH) -> str:
    return _texts(build_reschedule_outcome_view(outcome, languages=languages, channel_id="C0INC", policy=_policy()))


# The scheduled view


def test_the_scheduled_view_shows_the_meeting_and_offers_reschedule_and_cancel() -> None:
    view = build_scheduled_view(MEETING, languages=ENGLISH, channel_id="C0INC", policy=_policy())

    texts = _texts(view)
    assert "scheduled for Wednesday, December 2, 2026 at 13:00 EST" in texts
    assert "https://calendar.example/abc123" in texts
    assert "Invited: ic@example.org, guest@example.org" in texts
    assert view["callback_id"] == SCHEDULED_CALLBACK_ID
    assert "submit" not in view
    [actions] = [block for block in view["blocks"] if block["type"] == "actions"]
    reschedule, cancel = actions["elements"]
    assert (reschedule["action_id"], reschedule["text"]["text"]) == (RESCHEDULE_ACTION_ID, "Reschedule")
    assert (cancel["action_id"], cancel["text"]["text"], cancel["style"]) == (CANCEL_ACTION_ID, "Cancel retro", "danger")
    assert cancel["value"] == "abc123"
    assert read_metadata(view["private_metadata"]) == ("C0INC", ENGLISH)


def test_the_scheduled_view_in_two_languages_has_a_line_per_language() -> None:
    view = build_scheduled_view(MEETING, languages=BOTH, channel_id="C0INC", policy=_policy())

    texts = _texts(view)
    assert "scheduled for Wednesday" in texts
    assert "prévue le mercredi" in texts


def test_the_cancel_button_asks_for_confirmation_in_every_language() -> None:
    """The dialog's capped labels show the first language, its text a line per language."""
    view = build_scheduled_view(MEETING, languages=BOTH, channel_id="C0INC", policy=_policy())

    [actions] = [block for block in view["blocks"] if block["type"] == "actions"]
    confirm = actions["elements"][1]["confirm"]
    assert {confirm[part]["type"] for part in ("title", "text", "confirm", "deny")} == {"plain_text"}
    assert (confirm["title"]["text"], confirm["confirm"]["text"], confirm["deny"]["text"], confirm["style"]) == (
        "Cancel this retro?",
        "Cancel the retro",
        "Keep it",
        "danger",
    )
    assert confirm["text"]["text"].split("\n") == [
        "The meeting is deleted from the calendar and its invitees are told.",
        "La rencontre est supprimée de l'agenda et les personnes invitées en sont avisées.",
    ]


# The cancel's outcomes


def _cancelled(outcome: CancelOutcome, languages: tuple[str, ...] = ENGLISH) -> str:
    view = build_cancel_outcome_view(outcome, languages=languages, channel_id="C0INC", policy=_policy())
    assert "submit" not in view
    return _texts(view)


def test_a_cancelled_meeting_names_when_it_was_in_each_language() -> None:
    texts = _cancelled(CancelOutcome(CancelState.CANCELLED, MEETING, notice_posted=True), BOTH)

    assert texts.split("\n") == [
        "The retro planned for Wednesday, December 2, 2026 at 13:00 EST is cancelled.",
        "La rétro prévue le mercredi 2 décembre 2026 à 13:00 EST est annulée.",
    ]


def test_a_cancel_whose_notice_was_not_posted_says_so() -> None:
    texts = _cancelled(CancelOutcome(CancelState.CANCELLED, MEETING, notice_posted=False))

    assert "The incident channel was not told that the retro is cancelled" in texts


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (CancelState.ENDED, "already taken place"),
        (CancelState.MISSING, "no longer on the calendar"),
        (CancelState.CHANGED, "nothing was cancelled"),
    ],
)
def test_a_cancel_that_deleted_nothing_says_why(state: CancelState, expected: str) -> None:
    assert expected in _cancelled(CancelOutcome(state))


# The reschedule view


def test_the_reschedule_view_has_its_own_ids_and_dispatches_nothing() -> None:
    view = _reschedule_view()

    assert view["callback_id"] == RESCHEDULE_CALLBACK_ID
    schedule_ids = {
        slack_views.REQUIRED_BLOCK_ID,
        slack_views.OPTIONAL_BLOCK_ID,
        slack_views.START_AFTER_BLOCK_ID,
        slack_views.REQUIRED_ACTION_ID,
        slack_views.OPTIONAL_ACTION_ID,
        slack_views.START_AFTER_ACTION_ID,
    }
    inputs = [block for block in view["blocks"] if block["type"] == "input"]
    ids = {block["block_id"] for block in inputs} | {block["element"]["action_id"] for block in inputs}
    assert not ids & schedule_ids
    assert all(not block.get("dispatch_action") for block in inputs)


def test_the_reschedule_view_offers_an_optional_time_a_start_offset_a_replace_box_and_prefilled_pickers() -> None:
    view = _reschedule_view()

    pick = _block(view, PICK_BLOCK_ID)
    assert (pick["element"]["type"], pick["optional"]) == ("datetimepicker", True)
    assert "not checked" in pick["hint"]["text"]
    days = _block(view, RESCHEDULE_START_AFTER_BLOCK_ID)["element"]
    assert days["initial_value"] == str(IncidentPostmortemSettings().default_start_offset_days)
    replace_box = _block(view, REPLACE_BLOCK_ID)
    assert replace_box["optional"] is True
    [option] = replace_box["element"]["options"]
    assert option["text"]["text"] == "Replace the invitees with the people below"
    assert _block(view, RESCHEDULE_REQUIRED_BLOCK_ID)["element"]["initial_users"] == ["U0IC", "U0OPS"]
    assert _block(view, RESCHEDULE_OPTIONAL_BLOCK_ID)["element"]["initial_users"] == ["U0BO"]
    assert _block(view, RESCHEDULE_REQUIRED_BLOCK_ID)["optional"] is True


def test_the_reschedule_view_names_calendar_only_invitees_that_replacing_removes() -> None:
    assert "removed if you replace the invitees: guest@example.org" in _texts(
        _reschedule_view(calendar_only=("guest@example.org",))
    )
    assert "removed if you replace" not in _texts(_reschedule_view())


# The outcome


def test_a_move_shows_the_new_time_link_and_invitees() -> None:
    moved = MEETING
    texts = _outcome(RescheduleOutcome(RescheduleState.RESCHEDULED, meeting=moved, previous_start=START, notice_posted=True))

    assert "The retro is moved to Wednesday, December 2, 2026 at 13:00 EST." in texts
    assert "https://calendar.example/abc123" in texts
    assert "Invited: ic@example.org, guest@example.org" in texts
    assert "not checked" not in texts
    assert "was not told" not in texts


def test_a_picked_time_unposted_notice_and_uninvited_role_holder_are_each_said() -> None:
    outcome = RescheduleOutcome(
        RescheduleState.RESCHEDULED, meeting=MEETING, picked=True, not_invited=("U0OPS",), notice_posted=False
    )

    texts = _outcome(outcome)

    assert "Calendars were not checked for this time." in texts
    assert "was not told about this meeting" in texts
    assert "They hold a role but are not invited: <@U0OPS>." in texts


def test_a_search_names_who_could_not_be_counted_on() -> None:
    search = SlotSearch(slot=None, optional_busy=(Attendee(None, "guest@example.org", False),))
    outcome = RescheduleOutcome(RescheduleState.RESCHEDULED, meeting=MEETING, search=search, notice_posted=True)

    assert "Busy at that time: guest@example.org" in _outcome(outcome)


@pytest.mark.parametrize("reason", list(NoSlotReason))
def test_no_slot_names_the_reason_and_says_the_retro_stays(reason: NoSlotReason) -> None:
    texts = _outcome(RescheduleOutcome(RescheduleState.NO_SLOT, reason=reason))

    assert "result.no_slot" not in texts
    assert "The retro stays at its current time." in texts


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (RescheduleState.ENDED, "This retro has already taken place"),
        (RescheduleState.MISSING, "no longer on the calendar"),
        (RescheduleState.PAST_TIME, "Pick a time in the future."),
        (RescheduleState.CHANGED, "The retro changed while you were choosing, so it was not moved."),
    ],
)
def test_an_outcome_without_a_move_says_why(state: RescheduleState, expected: str) -> None:
    assert expected in _outcome(RescheduleOutcome(state))


def test_a_changed_meeting_in_french_offers_the_meeting_again() -> None:
    texts = _outcome(RescheduleOutcome(RescheduleState.CHANGED), languages=("fr-FR",))

    assert "La rétro a changé pendant votre choix" in texts


# The role refusal


def test_the_role_refusal_names_the_roles_in_each_language() -> None:
    roles = (IncidentRole.INCIDENT_COMMANDER, IncidentRole.POSTMORTEM_OWNER)

    view = build_error_view("error.role_required", languages=BOTH, channel_id="C0INC", roles=roles)

    texts = _texts(view)
    assert "Only the incident commander or postmortem owner can change the booked retro" in texts
    assert "Seul le commandant d'incident ou responsable du postmortem peut modifier" in texts


def test_the_reschedule_and_scheduled_views_record_the_meeting_version_shown() -> None:
    scheduled = build_scheduled_view(replace(MEETING, version='"shown"'), languages=ENGLISH, channel_id="C0INC", policy=_policy())

    assert read_meeting_version(_reschedule_view()["private_metadata"]) == '"shown"'
    assert read_meeting_version(scheduled["private_metadata"]) == '"shown"'


@pytest.mark.parametrize("private_metadata", [view_metadata("C0INC", ENGLISH), "not json", "[]", '{"meeting_version": 3}'])
def test_metadata_without_a_usable_version_reads_as_none(private_metadata: str) -> None:
    assert read_meeting_version(private_metadata) is None
