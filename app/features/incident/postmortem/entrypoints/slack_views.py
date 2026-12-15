"""Views of the postmortem schedule flow: pure builders over the prefill, the settings and the outcome.

The schedule view has two user pickers (Must attend, defaulting to the incident's
role holders; Invite, defaulting to the channel's other people; anyone in the
workspace may be added), the number of days before the search starts, the rules
the search applies (from the [incident_postmortem] settings) and, once a preview
ran, who cannot be counted on. Each picker and the number of days dispatch their
changes, so the view is redrawn with a fresh preview. The working, outcome and error
views replace it after submission. entrypoints/slack.py opens and updates them. When the
incident had a meeting that ended or was deleted outside the bot, the view's first line
says so (``previous_line``), in a block of its own so a redraw can keep it.

An upcoming meeting opens the scheduled view instead: its time, link and invitees
(addresses, shown only in this view private to the viewer), and a Reschedule and a
Cancel button with no submit. Cancel carries the meeting's id and asks for confirmation
in a Slack dialog; its outcome view replaces the scheduled view. Reschedule pushes the reschedule view, whose inputs carry their own
ids and dispatch nothing: an optional time the person picks (taken unchecked), the
number of days, a box that makes the two pickers replace the invitees, the pickers
prefilled as the schedule view's, and the event's invitees no picker can hold, which
replacing removes. Its outcome view replaces it after submission.

Every string comes from the ``incident_postmortem`` catalogue in ``languages``: the
opener's language from a command, the instance languages from a button whose payload
names none (decisions/languages.md). With several languages a body text has one line
per language and an input label joins them with " / "; the title, submit and close,
which Slack caps at 24 characters, show the first language. The private metadata
carries the channel and the languages, never the incident, which the submission
reads fresh.
"""

import json
from collections.abc import Callable, Collection, Sequence
from datetime import datetime
from typing import Any

from features.incident.common.vocabulary import IncidentRole
from features.incident.core.api import ScheduledMeeting
from features.incident.postmortem.domain import Attendee, AttendeeOverview, SlotPolicy, SlotSearch, local_time
from features.incident.postmortem.entrypoints.texts import roles_text, text, when_text
from features.incident.postmortem.service.meeting import (
    CancelOutcome,
    CancelState,
    MeetingState,
    MeetingView,
    RescheduleOutcome,
    RescheduleState,
)
from features.incident.postmortem.service.schedule import ScheduleOutcome, ScheduleState
from features.incident.postmortem.settings import IncidentPostmortemSettings

SCHEDULE_CALLBACK_ID = "incident.postmortem.schedule"
REQUIRED_BLOCK_ID = "postmortem_required"
REQUIRED_ACTION_ID = "incident.postmortem.schedule.required"
OPTIONAL_BLOCK_ID = "postmortem_optional"
OPTIONAL_ACTION_ID = "incident.postmortem.schedule.optional"
PREVIOUS_BLOCK_ID = "postmortem_previous"
START_AFTER_BLOCK_ID = "postmortem_start_after"
START_AFTER_ACTION_ID = "incident.postmortem.schedule.start_after"
SCHEDULED_CALLBACK_ID = "incident.postmortem.scheduled"
RESCHEDULE_ACTION_ID = "incident.postmortem.meeting.reschedule"
CANCEL_ACTION_ID = "incident.postmortem.meeting.cancel"
RESCHEDULE_CALLBACK_ID = "incident.postmortem.reschedule"
PICK_BLOCK_ID = "postmortem_reschedule_pick"
PICK_ACTION_ID = "incident.postmortem.reschedule.pick"
RESCHEDULE_START_AFTER_BLOCK_ID = "postmortem_reschedule_start_after"
RESCHEDULE_START_AFTER_ACTION_ID = "incident.postmortem.reschedule.start_after"
REPLACE_BLOCK_ID = "postmortem_reschedule_replace"
REPLACE_ACTION_ID = "incident.postmortem.reschedule.replace"
REPLACE_VALUE = "replace"
RESCHEDULE_REQUIRED_BLOCK_ID = "postmortem_reschedule_required"
RESCHEDULE_REQUIRED_ACTION_ID = "incident.postmortem.reschedule.required"
RESCHEDULE_OPTIONAL_BLOCK_ID = "postmortem_reschedule_optional"
RESCHEDULE_OPTIONAL_ACTION_ID = "incident.postmortem.reschedule.optional"


def view_metadata(channel_id: str, languages: Sequence[str], meeting_version: str | None = None) -> str:
    """The private metadata of every postmortem view: the channel, the view's languages and, when given, the meeting version shown."""
    data: dict[str, Any] = {"channel_id": channel_id, "languages": list(languages)}
    if meeting_version is not None:
        data["meeting_version"] = meeting_version
    return json.dumps(data)


def read_meeting_version(private_metadata: str) -> str | None:
    """The meeting version ``view_metadata`` stored; ``None`` when the view records none or its metadata cannot be read."""
    try:
        version = json.loads(private_metadata).get("meeting_version")
    except AttributeError, ValueError:
        return None
    return version if isinstance(version, str) else None


def read_metadata(private_metadata: str) -> tuple[str, tuple[str, ...]]:
    """The channel and the languages ``view_metadata`` stored."""
    data = json.loads(private_metadata)
    return str(data["channel_id"]), tuple(str(language) for language in data["languages"])


def previous_line(previous: MeetingView, *, languages: Sequence[str], policy: SlotPolicy) -> str | None:
    """What became of the incident's previous meeting (ended, or deleted from the calendar); ``None`` without one."""
    if previous.state is MeetingState.MISSING:
        return _body("schedule.missing", languages)
    meeting = previous.meeting
    if previous.state is not MeetingState.ENDED or meeting is None:
        return None
    return _when("schedule.follow_up", meeting, languages, policy)


def build_schedule_view(
    *,
    languages: Sequence[str],
    channel_id: str,
    required: Sequence[str],
    optional: Sequence[str],
    settings: IncidentPostmortemSettings,
    policy: SlotPolicy,
    now: datetime,
    overview: AttendeeOverview | None = None,
    start_after_days: int | None = None,
    preview_failed: bool = False,
    previous: str | None = None,
) -> dict[str, Any]:
    """The schedule view, its pickers prefilled; ``overview`` adds the preview's warnings.

    ``start_after_days`` keeps the number a person entered (the setting's default
    otherwise); ``preview_failed`` says the calendars could not be read for the preview;
    ``previous`` is the ``previous_line`` shown first.
    """
    blocks: list[dict[str, Any]] = [{**_section(previous), "block_id": PREVIOUS_BLOCK_ID}] if previous else []
    blocks += [
        _section(_body("schedule.intro", languages)),
        _context(_body("schedule.rules", languages, **_rules(policy, now))),
        _users_input(REQUIRED_BLOCK_ID, REQUIRED_ACTION_ID, "schedule.required", languages, required, optional=False),
        _users_input(OPTIONAL_BLOCK_ID, OPTIONAL_ACTION_ID, "schedule.optional", languages, optional, optional=True),
        _days_input(START_AFTER_BLOCK_ID, START_AFTER_ACTION_ID, languages, settings, start_after_days, dispatch=True),
    ]
    if overview is not None and overview.always_busy:
        blocks.append(_context(_body("schedule.warning.busy", languages, names=_names(overview.always_busy))))
    if overview is not None and overview.unknown:
        blocks.append(_context(_body("schedule.warning.unknown", languages, names=_names(overview.unknown))))
    if preview_failed:
        blocks.append(_context(_body("schedule.warning.preview_failed", languages)))
    return {
        "type": "modal",
        "callback_id": SCHEDULE_CALLBACK_ID,
        "title": _plain(_capped("schedule.title", languages)),
        "submit": _plain(_capped("schedule.submit", languages)),
        "close": _plain(_capped("schedule.close", languages)),
        "private_metadata": view_metadata(channel_id, languages),
        "blocks": blocks,
    }


def build_working_view(
    *, languages: Sequence[str], channel_id: str, key: str = "working.text", title: str = "working.title"
) -> dict[str, Any]:
    """The view shown while the search (or, under its own ``key`` and ``title``, the cancel) runs."""
    return _result_view(languages, channel_id, [_section(_body(key, languages))], title=title)


def build_outcome_view(
    outcome: ScheduleOutcome, *, languages: Sequence[str], channel_id: str, policy: SlotPolicy
) -> dict[str, Any]:
    """The view after a schedule: the meeting booked, recreated or already scheduled, or why there is none.

    An existing meeting is shown with its time, link and invitees; this view offers no
    action on it.
    """
    meeting = outcome.meeting
    if outcome.state is ScheduleState.LIMIT_REACHED:
        return _result_view(languages, channel_id, [_section(_body("result.limit_reached", languages))])
    if outcome.state is ScheduleState.NO_SLOT or meeting is None:
        blocked = outcome.search.blocking_required if outcome.search is not None else ()
        reason = outcome.reason.value if outcome.reason is not None else "no_candidate"
        blocks = [_section(_body(f"result.no_slot.{reason}", languages, names=_names(blocked)))]
        return _result_view(languages, channel_id, blocks)

    key = {
        ScheduleState.BOOKED: "result.booked",
        ScheduleState.RECREATED: "result.recreated",
        ScheduleState.ALREADY_SCHEDULED: "result.already",
    }[outcome.state]
    blocks = _meeting_blocks(meeting, key, languages, policy)
    if outcome.state is not ScheduleState.ALREADY_SCHEDULED and not outcome.notice_posted:
        blocks.append(_context(_body("result.notice_not_posted", languages)))
    if outcome.holidays_unavailable:
        blocks.append(_context(_body("result.holidays_unavailable", languages)))
    blocks += _search_lines(outcome.search, languages)
    return _result_view(languages, channel_id, blocks)


def build_scheduled_view(
    meeting: ScheduledMeeting, *, languages: Sequence[str], channel_id: str, policy: SlotPolicy
) -> dict[str, Any]:
    """The upcoming meeting: its time, link and invitees, and the Reschedule and Cancel buttons; no submit."""
    blocks = _meeting_blocks(meeting, "scheduled.text", languages, policy)
    blocks.append(
        {
            "type": "actions",
            "elements": [
                {"type": "button", "action_id": RESCHEDULE_ACTION_ID, "text": _plain(_capped("scheduled.reschedule", languages))},
                {
                    "type": "button",
                    "action_id": CANCEL_ACTION_ID,
                    "text": _plain(_capped("scheduled.cancel", languages)),
                    "style": "danger",
                    "value": meeting.id,
                    "confirm": {
                        "title": _plain(_capped("cancel.confirm.title", languages)),
                        "text": _plain(_body("cancel.confirm.text", languages)),
                        "confirm": _plain(_capped("cancel.confirm.yes", languages)),
                        "deny": _plain(_capped("cancel.confirm.no", languages)),
                        "style": "danger",
                    },
                },
            ],
        }
    )
    return {
        "type": "modal",
        "callback_id": SCHEDULED_CALLBACK_ID,
        "title": _plain(_capped("schedule.title", languages)),
        "close": _plain(_capped("result.close", languages)),
        "private_metadata": view_metadata(channel_id, languages, meeting.version),
        "blocks": blocks,
    }


def build_reschedule_view(
    *,
    languages: Sequence[str],
    channel_id: str,
    meeting_version: str | None,
    required: Sequence[str],
    optional: Sequence[str],
    calendar_only: Sequence[str],
    settings: IncidentPostmortemSettings,
) -> dict[str, Any]:
    """The reschedule view, pushed over the scheduled view; ``calendar_only`` are the addresses replacing removes.

    ``meeting_version`` is the version of the meeting the person was shown; the submission acts on it.
    """
    blocks: list[dict[str, Any]] = [
        _section(_body("reschedule.intro", languages)),
        {
            "type": "input",
            "block_id": PICK_BLOCK_ID,
            "optional": True,
            "label": _plain(_label("reschedule.pick.label", languages)),
            "hint": _plain(_label("reschedule.pick.hint", languages)),
            "element": {"type": "datetimepicker", "action_id": PICK_ACTION_ID},
        },
        _days_input(RESCHEDULE_START_AFTER_BLOCK_ID, RESCHEDULE_START_AFTER_ACTION_ID, languages, settings, None, dispatch=False),
        {
            "type": "input",
            "block_id": REPLACE_BLOCK_ID,
            "optional": True,
            "label": _plain(_label("reschedule.replace.label", languages)),
            "element": {
                "type": "checkboxes",
                "action_id": REPLACE_ACTION_ID,
                "options": [{"text": _plain(_label("reschedule.replace.option", languages)), "value": REPLACE_VALUE}],
            },
        },
        _users_input(
            RESCHEDULE_REQUIRED_BLOCK_ID,
            RESCHEDULE_REQUIRED_ACTION_ID,
            "schedule.required",
            languages,
            required,
            optional=True,
            dispatch=False,
        ),
        _users_input(
            RESCHEDULE_OPTIONAL_BLOCK_ID,
            RESCHEDULE_OPTIONAL_ACTION_ID,
            "schedule.optional",
            languages,
            optional,
            optional=True,
            dispatch=False,
        ),
    ]
    if calendar_only:
        blocks.append(_context(_body("reschedule.calendar_only", languages, names=", ".join(calendar_only))))
    return {
        "type": "modal",
        "callback_id": RESCHEDULE_CALLBACK_ID,
        "title": _plain(_capped("reschedule.title", languages)),
        "submit": _plain(_capped("reschedule.submit", languages)),
        "close": _plain(_capped("reschedule.close", languages)),
        "private_metadata": view_metadata(channel_id, languages, meeting_version),
        "blocks": blocks,
    }


def build_reschedule_outcome_view(
    outcome: RescheduleOutcome, *, languages: Sequence[str], channel_id: str, policy: SlotPolicy
) -> dict[str, Any]:
    """The view after a reschedule: the meeting moved, or why it was not."""
    blocks: list[dict[str, Any]]
    if outcome.state is RescheduleState.RESCHEDULED and outcome.meeting is not None:
        blocks = _meeting_blocks(outcome.meeting, "result.rescheduled", languages, policy)
        if outcome.picked:
            blocks.append(_context(_body("result.picked_unchecked", languages)))
        if not outcome.notice_posted:
            blocks.append(_context(_body("result.notice_not_posted", languages)))
        if outcome.holidays_unavailable:
            blocks.append(_context(_body("result.holidays_unavailable", languages)))
        blocks += _search_lines(outcome.search, languages)
    elif outcome.state is RescheduleState.NO_SLOT:
        blocked = outcome.search.blocking_required if outcome.search is not None else ()
        reason = outcome.reason.value if outcome.reason is not None else "no_candidate"
        blocks = [
            _section(_body(f"result.no_slot.{reason}", languages, names=_names(blocked))),
            _context(_body("result.not_moved", languages)),
        ]
    else:
        key = {
            RescheduleState.ENDED: "error.meeting_ended",
            RescheduleState.MISSING: "error.meeting_missing",
            RescheduleState.PAST_TIME: "error.time_in_past",
            RescheduleState.CHANGED: "result.changed",
        }.get(outcome.state, "error.failed")
        blocks = [_section(_body(key, languages))]
    if outcome.not_invited:
        mentions = ", ".join(f"<@{account}>" for account in outcome.not_invited)
        blocks.append(_context(_body("result.not_invited", languages, names=mentions)))
    return _result_view(languages, channel_id, blocks, title="reschedule.title", callback_id=RESCHEDULE_CALLBACK_ID)


def build_cancel_outcome_view(
    outcome: CancelOutcome, *, languages: Sequence[str], channel_id: str, policy: SlotPolicy
) -> dict[str, Any]:
    """The view after a cancel: the meeting cancelled, or why it was not."""
    if outcome.state is CancelState.CANCELLED and outcome.meeting is not None:
        blocks = [_section(_when("result.cancelled", outcome.meeting, languages, policy))]
        if not outcome.notice_posted:
            blocks.append(_context(_body("result.cancel_not_posted", languages)))
    else:
        key = {
            CancelState.ENDED: "error.meeting_ended",
            CancelState.MISSING: "error.meeting_missing",
            CancelState.CHANGED: "result.cancel_changed",
        }.get(outcome.state, "error.cancel_failed")
        blocks = [_section(_body(key, languages))]
    return _result_view(languages, channel_id, blocks, title="cancel.title")


def build_error_view(
    key: str,
    *,
    languages: Sequence[str],
    channel_id: str,
    roles: Collection[IncidentRole] = (),
    title: str = "schedule.title",
) -> dict[str, Any]:
    """A refusal or failure under ``key``; ``roles`` fills a role refusal's roles in each language."""
    return _result_view(languages, channel_id, [_section(refusal_text(key, languages, roles))], title=title)


def refusal_text(key: str, languages: Sequence[str], roles: Collection[IncidentRole] = ()) -> str:
    """The refusal or failure ``key``, one line per language, its ``{roles}`` (when it has any) named in each."""
    return _lines(languages, lambda language: text(key, language, roles=roles_text(roles, language)))


def _result_view(
    languages: Sequence[str],
    channel_id: str,
    blocks: list[dict[str, Any]],
    *,
    title: str = "schedule.title",
    callback_id: str = SCHEDULE_CALLBACK_ID,
) -> dict[str, Any]:
    return {
        "type": "modal",
        "callback_id": callback_id,
        "title": _plain(_capped(title, languages)),
        "close": _plain(_capped("result.close", languages)),
        "private_metadata": view_metadata(channel_id, languages),
        "blocks": blocks,
    }


def _rules(policy: SlotPolicy, now: datetime) -> dict[str, str]:
    """The rules sentence's values; the zone abbreviation is today's (it changes with daylight saving time)."""
    return {
        "duration": str(int(policy.duration.total_seconds() // 60)),
        "start": policy.window_start.strftime("%H:%M"),
        "end": policy.window_end.strftime("%H:%M"),
        "zone": local_time(now, policy).zone,
        "quorum": str(policy.optional_quorum_percent),
    }


def _users_input(
    block_id: str,
    action_id: str,
    key: str,
    languages: Sequence[str],
    users: Sequence[str],
    *,
    optional: bool,
    dispatch: bool = True,
) -> dict[str, Any]:
    element: dict[str, Any] = {"type": "multi_users_select", "action_id": action_id}
    if users:
        element["initial_users"] = list(users)
    return {
        "type": "input",
        "block_id": block_id,
        "dispatch_action": dispatch,
        "optional": optional,
        "label": _plain(_label(f"{key}.label", languages)),
        "hint": _plain(_label(f"{key}.hint", languages)),
        "element": element,
    }


def _days_input(
    block_id: str,
    action_id: str,
    languages: Sequence[str],
    settings: IncidentPostmortemSettings,
    days: int | None,
    *,
    dispatch: bool,
) -> dict[str, Any]:
    """The number of days before the search starts, bounded by the settings; ``None`` takes the default."""
    return {
        "type": "input",
        "block_id": block_id,
        "dispatch_action": dispatch,
        "label": _plain(_label("schedule.start_after.label", languages)),
        "element": {
            "type": "number_input",
            "action_id": action_id,
            "is_decimal_allowed": False,
            "initial_value": str(settings.default_start_offset_days if days is None else days),
            "min_value": "0",
            "max_value": str(settings.max_start_offset_days),
        },
    }


def _search_lines(search: SlotSearch | None, languages: Sequence[str]) -> list[dict[str, Any]]:
    """The people a found slot could not count on, one context line per group."""
    if search is None:
        return []
    groups = (
        ("required_unknown", search.required_unknown),
        ("optional_busy", search.optional_busy),
        ("optional_unknown", search.optional_unknown),
        ("excluded_optional", search.excluded_optional),
    )
    return [_context(_body(f"result.{group}", languages, names=_names(people))) for group, people in groups if people]


def _meeting_blocks(meeting: ScheduledMeeting, key: str, languages: Sequence[str], policy: SlotPolicy) -> list[dict[str, Any]]:
    """The meeting's time under ``key``, its link and its invitees' addresses (private views only)."""
    return [
        _section(_when(key, meeting, languages, policy)),
        _section(_body("result.link", languages, url=meeting.url)),
        _context(_body("result.attendees", languages, names=", ".join(meeting.attendees))),
    ]


def _names(attendees: Sequence[Attendee]) -> str:
    """A mention per known account; an invitee known only by the calendar by its address (these views are private)."""
    return ", ".join(f"<@{attendee.account_id}>" if attendee.account_id else str(attendee.email) for attendee in attendees)


def _capped(key: str, languages: Sequence[str]) -> str:
    """A label Slack caps: the first language only (decisions/languages.md)."""
    return text(key, languages[0])


def _label(key: str, languages: Sequence[str]) -> str:
    """An uncapped label: every language, joined by " / "."""
    return " / ".join(text(key, language) for language in languages)


def _body(key: str, languages: Sequence[str], **variables: str) -> str:
    """A body text: one line per language."""
    return _lines(languages, lambda language: text(key, language, **variables))


def _when(key: str, meeting: ScheduledMeeting, languages: Sequence[str], policy: SlotPolicy) -> str:
    """A body text naming the meeting's start in each language."""
    return _lines(languages, lambda language: text(key, language, when=when_text(meeting.start, policy, language)))


def _lines(languages: Sequence[str], line: Callable[[str], str]) -> str:
    return "\n".join(line(language) for language in languages)


def _plain(value: str) -> dict[str, Any]:
    return {"type": "plain_text", "text": value, "emoji": True}


def _section(value: str) -> dict[str, Any]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": value}}


def _context(value: str) -> dict[str, Any]:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": value}]}
