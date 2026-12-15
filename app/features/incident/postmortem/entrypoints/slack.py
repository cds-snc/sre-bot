"""Slack entry point for scheduling the incident's retro meeting (the postmortem meeting).

``/sre incident schedule``, with or without ``retro`` after it, and the stale notice's
schedule button open the schedule view on the channel's incident, its pickers prefilled
by ``prepare_schedule`` (slack_views.py). The command answers in the invoker's
language; a button press names none, so its view is in the instance languages
(decisions/languages.md). The view carries the channel and its languages in its
private metadata.

Each picker and the number of days dispatch their changes: ``preview`` runs and the
view is redrawn with who cannot be counted on, keeping what the person entered. The
submission acks with the working view, then runs ``schedule`` and replaces it with the
outcome (booked, recreated, already scheduled, no slot) or the refusal; an unexpected
error also ends on the refusal, never on the working view.

When the incident's meeting is upcoming, the command and the button open the scheduled
view instead. When it has ended, the schedule view books a follow-up and opens only for
a person who may change the meeting (anyone else is told privately which roles may);
when it was deleted from the calendar, the schedule view says so. A redraw keeps that
first line. The scheduled view's Cancel button, confirmed in Slack's dialog, shows a
working view, runs ``cancel`` on the meeting the button names, and ends on the outcome,
the refusal or the failure. Its Reschedule button pushes the reschedule view once the person passes the role check
(``prepare_reschedule``), or pushes the refusal naming the roles. The reschedule's
submission answers a picked time in the past as a field error; otherwise it acks
with the working view, runs ``reschedule`` (role-checked again), replaces the pushed
view with the outcome and refreshes the scheduled view beneath it with the meeting as
it now stands (moved, or changed by someone else meanwhile). A failed refresh is
logged: Slack documents updating a view by id, not one under a pushed view.

The stale notice's button is a Block Kit action under the id ``common/`` shares with
response, which renders it. Notices posted before carry a legacy attachment
(callback ``archive_channel``, value ``schedule_retro``), answered through a
value-scoped alias (decisions/transport-slack.md). ``register`` attaches all of them
through the Slack registrar.

Handlers open one service scope and run the services in one event loop
(``asyncio.run``, the sync Bolt edge). Views and private lines go through the reply
sender, never the raw Slack client.
"""

import asyncio
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import structlog

from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from contracts.services import ServiceScopeOpener
from contracts.slack.models import CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender
from features.incident.common.vocabulary import SCHEDULE_POSTMORTEM_ACTION_ID, IncidentRole
from features.incident.core.api import check_incident_role
from features.incident.postmortem import providers
from features.incident.postmortem.domain import HolidayLookupFailure, SlotPolicy
from features.incident.postmortem.entrypoints.scope import IncidentScope, incident_scope, language_policy, shared_languages
from features.incident.postmortem.entrypoints.slack_views import (
    CANCEL_ACTION_ID,
    OPTIONAL_ACTION_ID,
    OPTIONAL_BLOCK_ID,
    PICK_ACTION_ID,
    PICK_BLOCK_ID,
    PREVIOUS_BLOCK_ID,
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
    START_AFTER_ACTION_ID,
    START_AFTER_BLOCK_ID,
    build_cancel_outcome_view,
    build_error_view,
    build_outcome_view,
    build_reschedule_outcome_view,
    build_reschedule_view,
    build_schedule_view,
    build_scheduled_view,
    build_working_view,
    previous_line,
    read_meeting_version,
    read_metadata,
    refusal_text,
)
from features.incident.postmortem.entrypoints.texts import DOMAIN, CatalogueScheduleTexts, text
from features.incident.postmortem.service.meeting import (
    CancelRequest,
    Invitees,
    MeetingState,
    MeetingView,
    RescheduleOutcome,
    RescheduleRequest,
    RescheduleState,
    cancel,
    current_meeting,
    meeting_state,
    prepare_reschedule,
    reschedule,
)
from features.incident.postmortem.service.schedule import (
    SchedulePorts,
    SchedulePrefill,
    ScheduleRequest,
    as_failure,
    prepare_schedule,
    preview,
    schedule,
)
from features.incident.postmortem.settings import IncidentPostmortemSettings, get_incident_postmortem_settings

logger = structlog.get_logger()

SCHEDULE_ATTACHMENT_ID = "incident.postmortem.schedule_attachment"
# The stale notice's legacy attachment: its schedule button, by value.
LEGACY_SCHEDULE_VALUES: Mapping[str, tuple[str, ...]] = {"archive_channel": ("schedule_retro",)}
# What may follow the command: nothing, or the one kind of meeting there is.
COMMAND_WORDS = frozenset({"", "retro"})


@dataclass(frozen=True)
class _Picks:
    """What the person entered in the schedule view."""

    required: tuple[str, ...]
    optional: tuple[str, ...]
    start_after_days: int


def register(registrar: SlackCommandRegistrar, scopes: ServiceScopeOpener) -> None:
    """Register the schedule command, the views' previews, buttons and submissions, and the stale notice's button.

    Args:
        registrar: Slack command registrar.
        scopes: Opens the service scope the incident store is built in.
    """

    def _dispatch(payload: CommandPayload) -> CommandResponse:
        return handle_schedule_command(payload, registrar.reply, scopes)

    def _press(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_schedule_press(ack, body, registrar.reply, scopes)

    def _preview(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_preview(ack, body, registrar.reply, scopes)

    def _submit(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_schedule_submission(ack, body, registrar.reply, scopes)

    def _reschedule_press(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_reschedule_press(ack, body, registrar.reply, scopes)

    def _cancel_press(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_cancel_press(ack, body, registrar.reply, scopes)

    def _reschedule_submit(ack: Callable[..., Any], body: dict[str, Any]) -> None:
        handle_reschedule_submission(ack, body, registrar.reply, scopes)

    registrar.register_command(
        command="schedule",
        handler=_dispatch,
        parent="sre.incident",
        description_key=f"{DOMAIN}.command.description",
        usage_hint="[retro]",
        examples=[""],
        example_keys=[f"{DOMAIN}.command.examples.default"],
    )
    for action_id in (REQUIRED_ACTION_ID, OPTIONAL_ACTION_ID, START_AFTER_ACTION_ID):
        registrar.register_block_action(action_id, _preview)
    registrar.register_view_submission(SCHEDULE_CALLBACK_ID, _submit)
    registrar.register_block_action(RESCHEDULE_ACTION_ID, _reschedule_press)
    registrar.register_block_action(CANCEL_ACTION_ID, _cancel_press)
    registrar.register_view_submission(RESCHEDULE_CALLBACK_ID, _reschedule_submit)
    registrar.register_block_action(SCHEDULE_POSTMORTEM_ACTION_ID, _press)
    registrar.register_attachment_action(SCHEDULE_ATTACHMENT_ID, _press, legacy_callback_values=LEGACY_SCHEDULE_VALUES)


def handle_schedule_command(payload: CommandPayload, reply: SlackReplySender, scopes: ServiceScopeOpener) -> CommandResponse:
    """Handle ``/sre incident schedule [retro]``: the scheduled view of an upcoming meeting, else the schedule view.

    Args:
        payload: Command payload; ``text`` is what followed the command and
            ``platform_metadata["trigger_id"]`` opens the view.
        reply: Interface used to open the view.
        scopes: Opens the service scope the incident store is built in.

    Returns:
        An empty ephemeral response once the view opened; otherwise a private line in
        the invoker's language: how to use the command, not an incident, who may book a
        follow-up, or the view could not open.
    """
    languages = language_policy(scopes).reply_languages(payload.user_locale)
    log = logger.bind(command="incident_schedule", user_id=payload.user_id, channel_id=payload.channel_id)
    if payload.text.strip().lower() not in COMMAND_WORDS:
        return _private(_render("command.usage", languages))
    if not payload.channel_id:
        return _private(_render("error.not_an_incident", languages))
    trigger_id = str(payload.platform_metadata.get("trigger_id", ""))
    if not trigger_id:
        log.warning("postmortem_schedule_no_trigger")
        return _private(_render("command.open_failed", languages))
    refusal = _open_view(reply, scopes, trigger_id, payload.channel_id, payload.user_id, languages, log)
    return _private(refusal) if refusal else CommandResponse(message="", ephemeral=True)


def handle_schedule_press(
    ack: Callable[..., Any], body: dict[str, Any], reply: SlackReplySender, scopes: ServiceScopeOpener
) -> None:
    """Handle the stale notice's schedule button (Block Kit or the legacy attachment): open the schedule view.

    Args:
        ack: Bolt ack callable, called first.
        body: The ``block_actions`` or ``interactive_message`` payload.
        reply: Interface used to open the view and tell the presser privately.
        scopes: Opens the service scope the incident store is built in.
    """
    ack()
    channel_id = str((body.get("channel") or {}).get("id", ""))
    user_id = str((body.get("user") or {}).get("id", ""))
    languages = language_policy(scopes).reply_languages(None)
    log = logger.bind(operation="postmortem_schedule_press", user_id=user_id, channel_id=channel_id)
    refusal = _open_view(reply, scopes, str(body.get("trigger_id", "")), channel_id, user_id, languages, log)
    if refusal:
        _tell(reply, channel_id, user_id, refusal, log)


def handle_preview(ack: Callable[..., Any], body: dict[str, Any], reply: SlackReplySender, scopes: ServiceScopeOpener) -> None:
    """Handle a change to a picker or to the number of days: redraw the view with a fresh preview.

    A preview that fails keeps the view and says the calendars could not be read; the
    submission reads them again.

    Args:
        ack: Bolt ack callable, called first.
        body: The ``block_actions`` payload of the schedule view.
        reply: Interface used to redraw the view.
        scopes: Opens the service scope the incident store is built in.
    """
    ack()
    view = body.get("view") or {}
    channel_id, languages = _metadata(view, scopes)
    settings = get_incident_postmortem_settings()
    picks = _picks(view, settings)
    policy = providers.slot_policy()
    now = datetime.now(UTC)
    log = logger.bind(operation="postmortem_schedule_preview", channel_id=channel_id)
    with incident_scope(scopes, channel_id) as scope:
        previewed = asyncio.run(
            preview(
                _ports(scope),
                scope.conversation,
                required=picks.required,
                optional=picks.optional,
                policy=policy,
                now=now,
                start_after_days=picks.start_after_days,
            )
        )
    if not previewed.is_success:
        log.warning("postmortem_schedule_preview_failed", error_code=previewed.error_code)
    redrawn = build_schedule_view(
        languages=languages,
        channel_id=channel_id,
        required=picks.required,
        optional=picks.optional,
        settings=settings,
        policy=policy,
        now=now,
        overview=previewed.data if previewed.is_success else None,
        start_after_days=picks.start_after_days,
        preview_failed=not previewed.is_success,
        previous=_shown_previous(view),
    )
    hash_ = view.get("hash")
    updated = reply.update_view(view_id=str(view.get("id", "")), view=redrawn, hash=str(hash_) if hash_ else None)
    if not updated.is_success:
        # A newer change redrew the view first (hash_conflict) or the person closed it: expected.
        log.info("postmortem_schedule_preview_not_shown", error_code=updated.error_code)


def handle_schedule_submission(
    ack: Callable[..., Any], body: dict[str, Any], reply: SlackReplySender, scopes: ServiceScopeOpener
) -> None:
    """Handle the schedule view's submission: show the working view, schedule, then show the outcome.

    Args:
        ack: Bolt ack callable, called first with the working view.
        body: The ``view_submission`` payload.
        reply: Interface used to replace the working view.
        scopes: Opens the service scope the incident store is built in.
    """
    view = body.get("view") or {}
    channel_id, languages = _metadata(view, scopes)
    ack(response_action="update", view=build_working_view(languages=languages, channel_id=channel_id))
    user_id = str((body.get("user") or {}).get("id", ""))
    log = logger.bind(operation="postmortem_schedule_submission", user_id=user_id, channel_id=channel_id)
    roles: Collection[IncidentRole] = ()
    # The working view is up from here: anything that raises ends on the failure view, never on it.
    try:
        settings = get_incident_postmortem_settings()
        roles = settings.meeting_change_roles
        picks = _picks(view, settings)
        policy = providers.slot_policy()
        with incident_scope(scopes, channel_id) as scope:
            texts = CatalogueScheduleTexts(shared_languages(language_policy(scopes), scope.conversation), policy)
            request = ScheduleRequest(
                user_id=user_id,
                required=picks.required,
                optional=picks.optional,
                start_after_days=picks.start_after_days,
                now=datetime.now(UTC),
            )
            result = asyncio.run(
                schedule(
                    _ports(scope),
                    scope.conversation,
                    request,
                    policy=policy,
                    holiday_failure=settings.holiday_lookup_failure,
                    texts=texts,
                    meeting_tenant=scope.meeting_tenant,
                    roles=roles,
                    max_meetings=settings.max_meetings,
                )
            )
    except Exception:
        log.exception("postmortem_schedule_crashed")
        result = OperationResult.permanent_error("the schedule raised", "POSTMORTEM_SCHEDULE_CRASHED")
    if result.is_success and result.data is not None:
        log.info("postmortem_schedule_done", state=result.data.state.value)
        shown = build_outcome_view(result.data, languages=languages, channel_id=channel_id, policy=policy)
    else:
        log.warning("postmortem_schedule_refused", operation_status=result.status.value, error_code=result.error_code)
        key = _refusal_key(result, role="error.follow_up_role_required")
        shown = build_error_view(key, languages=languages, channel_id=channel_id, roles=roles)
    updated = reply.update_view(view_id=str(view.get("id", "")), view=shown)
    if not updated.is_success:
        log.warning("postmortem_schedule_outcome_not_shown", error_code=updated.error_code)


def _open_view(
    reply: SlackReplySender,
    scopes: ServiceScopeOpener,
    trigger_id: str,
    channel_id: str,
    opener: str,
    languages: Sequence[str],
    log: structlog.stdlib.BoundLogger,
) -> str | None:
    """Open the scheduled view of an upcoming meeting, else the prefilled schedule view; return the refusal to tell privately."""
    policy = providers.slot_policy()
    settings = get_incident_postmortem_settings()
    roles = settings.meeting_change_roles
    now = datetime.now(UTC)
    with incident_scope(scopes, channel_id) as scope:
        prefill, current = asyncio.run(_opening(scope, opener, roles, now, log))
    if not prefill.is_success or prefill.data is None:
        log.warning("postmortem_schedule_refused", operation_status=prefill.status.value, error_code=prefill.error_code)
        return refusal_text(_refusal_key(prefill, role="error.follow_up_role_required"), languages, roles)
    if current.state is MeetingState.UPCOMING and current.meeting is not None:
        view = build_scheduled_view(current.meeting, languages=languages, channel_id=channel_id, policy=policy)
    else:
        view = build_schedule_view(
            languages=languages,
            channel_id=channel_id,
            required=prefill.data.required,
            optional=prefill.data.optional,
            settings=settings,
            policy=policy,
            now=now,
            previous=previous_line(current, languages=languages, policy=policy),
        )
    opened = reply.open_view(trigger_id=trigger_id, view=view)
    if not opened.is_success:
        log.warning("postmortem_schedule_open_failed", error=opened.message, error_code=opened.error_code)
        return _render("command.open_failed", languages)
    log.info("postmortem_schedule_opened", incident_id=prefill.data.incident.id, meeting_state=current.state.value)
    return None


async def _opening(
    scope: IncidentScope,
    opener: str,
    roles: Collection[IncidentRole],
    now: datetime,
    log: structlog.stdlib.BoundLogger,
) -> tuple[OperationResult[SchedulePrefill], MeetingView]:
    """The schedule view's prefill and where the incident's meeting stands.

    Without a meeting reference the calendar is not touched. After an ended meeting the
    prefill is the role refusal for an opener who may not book a follow-up. A meeting
    that cannot be read opens the schedule view (logged at warning): its submission reads
    the meeting again, and checks the role again.
    """
    none = MeetingView(MeetingState.NONE)
    prefill = await prepare_schedule(scope.incidents, providers.incident_conversation(), scope.conversation, opener=opener)
    if not prefill.is_success or prefill.data is None or prefill.data.incident.postmortem_meeting is None:
        return prefill, none
    state = await meeting_state(providers.meeting_scheduler(), prefill.data.incident, now=now)
    if not state.is_success or state.data is None:
        log.warning("postmortem_meeting_state_unreadable", error_code=state.error_code)
        return prefill, none
    if state.data.state is MeetingState.ENDED:
        allowed = check_incident_role(prefill.data.incident, opener, roles)
        if not allowed.is_success:
            return as_failure(allowed), state.data
    return prefill, state.data


def handle_cancel_press(
    ack: Callable[..., Any], body: dict[str, Any], reply: SlackReplySender, scopes: ServiceScopeOpener
) -> None:
    """Handle the scheduled view's confirmed Cancel button: show the working view, cancel, then show the outcome.

    Args:
        ack: Bolt ack callable, called first.
        body: The ``block_actions`` payload of the scheduled view; the button's value names the meeting.
        reply: Interface used to replace the scheduled view.
        scopes: Opens the service scope the incident store is built in.
    """
    ack()
    view = body.get("view") or {}
    view_id = str(view.get("id", ""))
    channel_id, languages = _metadata(view, scopes)
    user_id = str((body.get("user") or {}).get("id", ""))
    meeting_id = next((str(a.get("value", "")) for a in body.get("actions") or () if a.get("action_id") == CANCEL_ACTION_ID), "")
    log = logger.bind(operation="postmortem_cancel_press", user_id=user_id, channel_id=channel_id)
    working = build_working_view(languages=languages, channel_id=channel_id, key="cancel.working", title="cancel.title")
    started = reply.update_view(view_id=view_id, view=working)
    if not started.is_success:
        log.info("postmortem_cancel_working_not_shown", error_code=started.error_code)
    roles: Collection[IncidentRole] = ()
    # The working view is up from here: anything that raises ends on the failure view, never on it.
    try:
        roles = get_incident_postmortem_settings().meeting_change_roles
        policy = providers.slot_policy()
        request = CancelRequest(
            user_id=user_id,
            meeting_id=meeting_id,
            now=datetime.now(UTC),
            seen_version=read_meeting_version(str(view.get("private_metadata", ""))),
        )
        with incident_scope(scopes, channel_id) as scope:
            texts = CatalogueScheduleTexts(shared_languages(language_policy(scopes), scope.conversation), policy)
            result = asyncio.run(cancel(_ports(scope), scope.conversation, request, texts=texts, roles=roles))
    except Exception:
        log.exception("postmortem_cancel_crashed")
        result = OperationResult.permanent_error("the cancel raised", "POSTMORTEM_CANCEL_CRASHED")
    if result.is_success and result.data is not None:
        log.info("postmortem_cancel_done", state=result.data.state.value)
        shown = build_cancel_outcome_view(result.data, languages=languages, channel_id=channel_id, policy=policy)
    else:
        log.warning("postmortem_cancel_refused", operation_status=result.status.value, error_code=result.error_code)
        key = _refusal_key(result, failed="error.cancel_failed")
        shown = build_error_view(key, languages=languages, channel_id=channel_id, roles=roles, title="cancel.title")
    updated = reply.update_view(view_id=view_id, view=shown)
    if not updated.is_success:
        log.warning("postmortem_cancel_outcome_not_shown", error_code=updated.error_code)


def handle_reschedule_press(
    ack: Callable[..., Any], body: dict[str, Any], reply: SlackReplySender, scopes: ServiceScopeOpener
) -> None:
    """Handle the scheduled view's Reschedule button: push the prefilled reschedule view, or the refusal.

    Args:
        ack: Bolt ack callable, called first.
        body: The ``block_actions`` payload of the scheduled view.
        reply: Interface used to push the view.
        scopes: Opens the service scope the incident store is built in.
    """
    ack()
    scheduled = body.get("view") or {}
    channel_id, languages = _metadata(scheduled, scopes)
    seen_version = read_meeting_version(str(scheduled.get("private_metadata", "")))
    user_id = str((body.get("user") or {}).get("id", ""))
    log = logger.bind(operation="postmortem_reschedule_press", user_id=user_id, channel_id=channel_id)
    settings = get_incident_postmortem_settings()
    roles = settings.meeting_change_roles
    with incident_scope(scopes, channel_id) as scope:
        prefill = asyncio.run(
            prepare_reschedule(_ports(scope), scope.conversation, user_id=user_id, roles=roles, now=datetime.now(UTC))
        )
    if not prefill.is_success or prefill.data is None:
        log.info("postmortem_reschedule_refused", operation_status=prefill.status.value, error_code=prefill.error_code)
        view = _reschedule_error(_refusal_key(prefill), languages, channel_id, roles)
    elif prefill.data.state is MeetingState.ENDED:
        view = _reschedule_error("error.meeting_ended", languages, channel_id, roles)
    elif prefill.data.state is not MeetingState.UPCOMING or prefill.data.meeting is None:
        view = _reschedule_error("error.meeting_missing", languages, channel_id, roles)
    elif seen_version is not None and seen_version != prefill.data.meeting.version:
        view = build_reschedule_outcome_view(
            RescheduleOutcome(state=RescheduleState.CHANGED),
            languages=languages,
            channel_id=channel_id,
            policy=providers.slot_policy(),
        )
    else:
        view = build_reschedule_view(
            languages=languages,
            channel_id=channel_id,
            meeting_version=prefill.data.meeting.version,
            required=prefill.data.required,
            optional=prefill.data.optional,
            calendar_only=prefill.data.calendar_only,
            settings=settings,
        )
    pushed = reply.push_view(trigger_id=str(body.get("trigger_id", "")), view=view)
    if not pushed.is_success:
        log.warning("postmortem_reschedule_push_failed", error=pushed.message, error_code=pushed.error_code)


def handle_reschedule_submission(
    ack: Callable[..., Any], body: dict[str, Any], reply: SlackReplySender, scopes: ServiceScopeOpener
) -> None:
    """Handle the reschedule view's submission: a past time is a field error; otherwise reschedule and show the outcome.

    Args:
        ack: Bolt ack callable, called first: with the field error, or with the working view.
        body: The ``view_submission`` payload of the pushed reschedule view.
        reply: Interface used to replace the working view and refresh the view beneath.
        scopes: Opens the service scope the incident store is built in.
    """
    view = body.get("view") or {}
    channel_id, languages = _metadata(view, scopes)
    now = datetime.now(UTC)
    picked = _picked(view)
    if picked is not None and picked <= now:
        ack(response_action="errors", errors={PICK_BLOCK_ID: _render("error.time_in_past", languages)})
        return
    ack(response_action="update", view=build_working_view(languages=languages, channel_id=channel_id))
    user_id = str((body.get("user") or {}).get("id", ""))
    log = logger.bind(operation="postmortem_reschedule_submission", user_id=user_id, channel_id=channel_id)
    roles: Collection[IncidentRole] = ()
    beneath: MeetingView | None = None
    # The working view is up from here: anything that raises ends on the failure view, never on it.
    try:
        settings = get_incident_postmortem_settings()
        roles = settings.meeting_change_roles
        picks = _reschedule_picks(view, settings)
        policy = providers.slot_policy()
        request = RescheduleRequest(
            user_id=user_id,
            start_after_days=picks.start_after_days,
            now=now,
            picked_start=picked,
            replace=Invitees(picks.required, picks.optional) if _replacing(view) else None,
            seen_version=read_meeting_version(str(view.get("private_metadata", ""))),
        )
        with incident_scope(scopes, channel_id) as scope:
            texts = CatalogueScheduleTexts(shared_languages(language_policy(scopes), scope.conversation), policy)
            result, beneath = asyncio.run(
                _reschedule_and_read(
                    _ports(scope),
                    scope,
                    request,
                    policy=policy,
                    holiday_failure=settings.holiday_lookup_failure,
                    texts=texts,
                    roles=roles,
                )
            )
    except Exception:
        log.exception("postmortem_reschedule_crashed")
        result = OperationResult.permanent_error("the reschedule raised", "POSTMORTEM_RESCHEDULE_CRASHED")
    if result.is_success and result.data is not None:
        log.info("postmortem_reschedule_done", state=result.data.state.value)
        shown = build_reschedule_outcome_view(result.data, languages=languages, channel_id=channel_id, policy=policy)
    else:
        log.warning("postmortem_reschedule_refused", operation_status=result.status.value, error_code=result.error_code)
        shown = _reschedule_error(_refusal_key(result), languages, channel_id, roles)
    updated = reply.update_view(view_id=str(view.get("id", "")), view=shown)
    if not updated.is_success:
        log.warning("postmortem_reschedule_outcome_not_shown", error_code=updated.error_code)
    root_view_id = str(view.get("root_view_id") or "")
    if beneath is not None and root_view_id:
        refreshed = reply.update_view(
            view_id=root_view_id, view=_beneath_view(beneath, languages=languages, channel_id=channel_id, policy=policy)
        )
        if not refreshed.is_success:
            log.warning("postmortem_scheduled_view_not_refreshed", error_code=refreshed.error_code)


async def _reschedule_and_read(
    ports: SchedulePorts,
    scope: IncidentScope,
    request: RescheduleRequest,
    *,
    policy: SlotPolicy,
    holiday_failure: HolidayLookupFailure,
    texts: CatalogueScheduleTexts,
    roles: Collection[IncidentRole],
) -> tuple[OperationResult[RescheduleOutcome], MeetingView | None]:
    """Reschedule, then the meeting to show beneath, or ``None`` to leave the view beneath as it is.

    The moved meeting after ``RESCHEDULED``; after ``ENDED`` or ``MISSING`` that state; after ``CHANGED`` the meeting as it now
    stands, read again (an unreadable one leaves the view beneath, logged at warning). Other outcomes moved nothing.
    """
    result = await reschedule(
        ports, scope.conversation, request, policy=policy, holiday_failure=holiday_failure, texts=texts, roles=roles
    )
    if not result.is_success or result.data is None:
        return result, None
    match result.data.state:
        case RescheduleState.RESCHEDULED:
            return result, MeetingView(MeetingState.UPCOMING, result.data.meeting)
        case RescheduleState.ENDED:
            return result, MeetingView(MeetingState.ENDED)
        case RescheduleState.MISSING:
            return result, MeetingView(MeetingState.MISSING)
        case RescheduleState.CHANGED:
            current = await current_meeting(ports, scope.conversation, now=request.now)
            if current.is_success and current.data is not None:
                return result, current.data
            logger.warning("postmortem_changed_meeting_unreadable", error_code=current.error_code)
    return result, None


def _beneath_view(beneath: MeetingView, *, languages: Sequence[str], channel_id: str, policy: SlotPolicy) -> dict[str, Any]:
    """The scheduled view of an upcoming meeting; otherwise why it can no longer be rescheduled, without the button."""
    if beneath.state is MeetingState.UPCOMING and beneath.meeting is not None:
        return build_scheduled_view(beneath.meeting, languages=languages, channel_id=channel_id, policy=policy)
    key = "error.meeting_ended" if beneath.state is MeetingState.ENDED else "error.meeting_missing"
    return build_error_view(key, languages=languages, channel_id=channel_id)


def _reschedule_error(key: str, languages: Sequence[str], channel_id: str, roles: Collection[IncidentRole]) -> dict[str, Any]:
    return build_error_view(key, languages=languages, channel_id=channel_id, roles=roles, title="reschedule.title")


def _ports(scope: IncidentScope) -> SchedulePorts:
    return SchedulePorts(
        incidents=scope.incidents,
        conversations=providers.incident_conversation(),
        scheduler=providers.meeting_scheduler(),
        availability=providers.calendar_availability(),
        holidays=providers.holiday_calendar(),
        attendees=providers.attendee_directory(),
        events=providers.event_sink(),
    )


def _picks(view: Mapping[str, Any], settings: IncidentPostmortemSettings) -> _Picks:
    """The schedule view's submitted or changed values."""
    return _read_picks(
        view,
        settings,
        (REQUIRED_BLOCK_ID, REQUIRED_ACTION_ID),
        (OPTIONAL_BLOCK_ID, OPTIONAL_ACTION_ID),
        (START_AFTER_BLOCK_ID, START_AFTER_ACTION_ID),
    )


def _reschedule_picks(view: Mapping[str, Any], settings: IncidentPostmortemSettings) -> _Picks:
    """The reschedule view's submitted pickers and number of days."""
    return _read_picks(
        view,
        settings,
        (RESCHEDULE_REQUIRED_BLOCK_ID, RESCHEDULE_REQUIRED_ACTION_ID),
        (RESCHEDULE_OPTIONAL_BLOCK_ID, RESCHEDULE_OPTIONAL_ACTION_ID),
        (RESCHEDULE_START_AFTER_BLOCK_ID, RESCHEDULE_START_AFTER_ACTION_ID),
    )


def _read_picks(
    view: Mapping[str, Any],
    settings: IncidentPostmortemSettings,
    required: tuple[str, str],
    optional: tuple[str, str],
    start_after: tuple[str, str],
) -> _Picks:
    """Two pickers and the number of days by (block, action) ids; a missing or unreadable number is the default."""
    raw = _value(view, *start_after).get("value")
    try:
        days = int(str(raw))
    except ValueError:
        days = settings.default_start_offset_days
    return _Picks(
        required=tuple(str(user) for user in _value(view, *required).get("selected_users") or ()),
        optional=tuple(str(user) for user in _value(view, *optional).get("selected_users") or ()),
        start_after_days=min(max(days, 0), settings.max_start_offset_days),
    )


def _shown_previous(view: Mapping[str, Any]) -> str | None:
    """The line about the previous meeting the open view shows, so a redraw keeps it without a calendar call."""
    blocks = view.get("blocks") or ()
    return next((str(block["text"]["text"]) for block in blocks if block.get("block_id") == PREVIOUS_BLOCK_ID), None)


def _picked(view: Mapping[str, Any]) -> datetime | None:
    """The time the person picked (Slack sends epoch seconds), or ``None``."""
    raw = _value(view, PICK_BLOCK_ID, PICK_ACTION_ID).get("selected_date_time")
    return datetime.fromtimestamp(int(raw), UTC) if isinstance(raw, int) else None


def _replacing(view: Mapping[str, Any]) -> bool:
    """Whether the replace-the-invitees box is ticked."""
    selected = _value(view, REPLACE_BLOCK_ID, REPLACE_ACTION_ID).get("selected_options") or ()
    return any(option.get("value") == REPLACE_VALUE for option in selected)


def _value(view: Mapping[str, Any], block_id: str, action_id: str) -> Mapping[str, Any]:
    values = (view.get("state") or {}).get("values") or {}
    return (values.get(block_id) or {}).get(action_id) or {}


def _metadata(view: Mapping[str, Any], scopes: ServiceScopeOpener) -> tuple[str, tuple[str, ...]]:
    """The view's channel and languages; a view that names none is in the instance languages, with no channel."""
    try:
        return read_metadata(str(view.get("private_metadata", "")))
    except KeyError, TypeError, ValueError:
        return "", language_policy(scopes).reply_languages(None)


def _refusal_key(result: OperationResult[Any], *, role: str = "error.role_required", failed: str = "error.failed") -> str:
    """The catalogue key of a refusal; ``role`` and ``failed`` are the action's own role refusal and failure."""
    if result.error_code == ErrorCode.NOT_AN_INCIDENT:
        return "error.not_an_incident"
    if result.error_code == ErrorCode.INCIDENT_ROLE_REQUIRED:
        return role
    return failed


def _tell(reply: SlackReplySender, channel_id: str, user_id: str, line: str, log: structlog.stdlib.BoundLogger) -> None:
    told = reply.post_ephemeral(channel_id=channel_id, user_id=user_id, text=line)
    if not told.is_success:
        log.warning("postmortem_schedule_private_line_failed", error_code=told.error_code)


def _render(key: str, languages: Sequence[str]) -> str:
    return "\n".join(text(key, language) for language in languages)


def _private(message: str) -> CommandResponse:
    return CommandResponse(message=message, ephemeral=True)
