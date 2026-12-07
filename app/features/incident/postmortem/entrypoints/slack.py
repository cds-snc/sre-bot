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
from collections.abc import Callable, Mapping, Sequence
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
from features.incident.common.vocabulary import SCHEDULE_POSTMORTEM_ACTION_ID
from features.incident.postmortem import providers
from features.incident.postmortem.entrypoints.scope import IncidentScope, incident_scope, language_policy, shared_languages
from features.incident.postmortem.entrypoints.slack_views import (
    OPTIONAL_ACTION_ID,
    OPTIONAL_BLOCK_ID,
    REQUIRED_ACTION_ID,
    REQUIRED_BLOCK_ID,
    SCHEDULE_CALLBACK_ID,
    START_AFTER_ACTION_ID,
    START_AFTER_BLOCK_ID,
    build_error_view,
    build_outcome_view,
    build_schedule_view,
    build_working_view,
    read_metadata,
)
from features.incident.postmortem.entrypoints.texts import DOMAIN, CatalogueScheduleTexts, text
from features.incident.postmortem.service.schedule import SchedulePorts, ScheduleRequest, prepare_schedule, preview, schedule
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
    """Register the schedule command, the view's previews and submission, and the stale notice's button.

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
    registrar.register_block_action(SCHEDULE_POSTMORTEM_ACTION_ID, _press)
    registrar.register_attachment_action(SCHEDULE_ATTACHMENT_ID, _press, legacy_callback_values=LEGACY_SCHEDULE_VALUES)


def handle_schedule_command(payload: CommandPayload, reply: SlackReplySender, scopes: ServiceScopeOpener) -> CommandResponse:
    """Handle ``/sre incident schedule [retro]`` by opening the schedule view on the channel's incident.

    Args:
        payload: Command payload; ``text`` is what followed the command and
            ``platform_metadata["trigger_id"]`` opens the view.
        reply: Interface used to open the view.
        scopes: Opens the service scope the incident store is built in.

    Returns:
        An empty ephemeral response once the view opened; otherwise a private line in
        the invoker's language: how to use the command, not an incident, or the view
        could not open.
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
    # The working view is up from here: anything that raises ends on the failure view, never on it.
    try:
        settings = get_incident_postmortem_settings()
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
        shown = build_error_view(_refusal_key(result), languages=languages, channel_id=channel_id)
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
    """Open the prefilled schedule view; return the refusal to tell privately, ``None`` once it opened."""
    with incident_scope(scopes, channel_id) as scope:
        prefill = asyncio.run(
            prepare_schedule(scope.incidents, providers.incident_conversation(), scope.conversation, opener=opener)
        )
    if not prefill.is_success or prefill.data is None:
        log.warning("postmortem_schedule_refused", operation_status=prefill.status.value, error_code=prefill.error_code)
        return _render(_refusal_key(prefill), languages)
    view = build_schedule_view(
        languages=languages,
        channel_id=channel_id,
        required=prefill.data.required,
        optional=prefill.data.optional,
        settings=get_incident_postmortem_settings(),
        policy=providers.slot_policy(),
        now=datetime.now(UTC),
    )
    opened = reply.open_view(trigger_id=trigger_id, view=view)
    if not opened.is_success:
        log.warning("postmortem_schedule_open_failed", error=opened.message, error_code=opened.error_code)
        return _render("command.open_failed", languages)
    log.info("postmortem_schedule_opened", incident_id=prefill.data.incident.id)
    return None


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
    """The submitted or changed values; a missing or unreadable number of days is the setting's default."""
    values = (view.get("state") or {}).get("values") or {}

    def users(block_id: str, action_id: str) -> tuple[str, ...]:
        selected = ((values.get(block_id) or {}).get(action_id) or {}).get("selected_users") or ()
        return tuple(str(user) for user in selected)

    raw = ((values.get(START_AFTER_BLOCK_ID) or {}).get(START_AFTER_ACTION_ID) or {}).get("value")
    try:
        days = int(str(raw))
    except ValueError:
        days = settings.default_start_offset_days
    return _Picks(
        required=users(REQUIRED_BLOCK_ID, REQUIRED_ACTION_ID),
        optional=users(OPTIONAL_BLOCK_ID, OPTIONAL_ACTION_ID),
        start_after_days=min(max(days, 0), settings.max_start_offset_days),
    )


def _metadata(view: Mapping[str, Any], scopes: ServiceScopeOpener) -> tuple[str, tuple[str, ...]]:
    """The view's channel and languages; a view that names none is in the instance languages, with no channel."""
    try:
        return read_metadata(str(view.get("private_metadata", "")))
    except KeyError, TypeError, ValueError:
        return "", language_policy(scopes).reply_languages(None)


def _refusal_key(result: OperationResult[Any]) -> str:
    return "error.not_an_incident" if result.error_code == ErrorCode.NOT_AN_INCIDENT else "error.failed"


def _tell(reply: SlackReplySender, channel_id: str, user_id: str, line: str, log: structlog.stdlib.BoundLogger) -> None:
    told = reply.post_ephemeral(channel_id=channel_id, user_id=user_id, text=line)
    if not told.is_success:
        log.warning("postmortem_schedule_private_line_failed", error_code=told.error_code)


def _render(key: str, languages: Sequence[str]) -> str:
    return "\n".join(text(key, language) for language in languages)


def _private(message: str) -> CommandResponse:
    return CommandResponse(message=message, ephemeral=True)
