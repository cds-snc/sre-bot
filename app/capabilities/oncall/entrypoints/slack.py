"""Slack entry points of the on-call capability: ``/sre rotations`` over the self-managed rotations.

The one case where a capability has entry points (decisions/oncall.md). Each command opens a service
scope, builds the scoped lookup or desk there, and bridges its async calls with one ``asyncio.run``
on the sync Bolt edge. Every string comes from the capability's catalogue (decisions/i18n.md): the
modal in the opener's language, the replies in the languages of a direct reply, all ephemeral.

- ``view <handle>``: the rotation's shifts, swaps applied when [oncall] managed_overrides is on; a
  swapped shift and one whose swap names someone off the roster are marked, never with a reason.
- ``swap <handle> <date> <@person>``: any date of a shift names it. A future shift is swapped whole;
  on the shift in progress the swap applies from now. Naming the scheduled member undoes a future
  swap and swaps the shift in progress back. The people it moves are told by direct message.
- ``timeoff add|list|remove``: the caller's own declared time off, by its dates, never by an id.

The caller is the Slack user of the command's workspace (decisions/people-and-accounts.md); members
act on their own shifts and time off, and anything else needs ``oncall.rotation.manage``.
"""

import asyncio
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import structlog

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.oncall.api import (
    ROTATIONS,
    OnCallLookup,
    Rotation,
    RotationDesk,
    RotationRefusal,
    ScheduleReference,
    Shift,
    build_oncall_lookup,
    build_rotation_desk,
)
from capabilities.oncall.domain import shift_day
from capabilities.oncall.service.messages import DOMAIN, date_token, hours_text, mention
from contracts.i18n.translator import Translator
from contracts.languages import LanguagePolicy, MultilingualText
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import slack_actor_reference
from contracts.slack.models import Argument, ArgumentType, CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender

logger = structlog.get_logger()

README_URL = "https://github.com/cds-snc/sre-bot/blob/main/app/capabilities/oncall/README.md"
# A user as Slack escapes it in command text (<@U123|name>), or a bare user id.
_USER = re.compile(r"^(?:<@([UW][A-Z0-9]+)(?:\|[^>]*)?>|([UW][A-Z0-9]+))$")


@dataclass(frozen=True)
class Wording:
    """The catalogue and the languages of one request: ``languages[0]`` for a view, all of them for a reply."""

    translator: Translator
    languages: tuple[str, ...]

    def view(self, key: str, **variables: str) -> str:
        """The key's wording in the opener's language."""
        return self.translator.translate(f"{DOMAIN}.{key}", self.languages[0], **variables)

    def reply(self, key: str, **variables: str) -> str:
        """The key's wording in each reply language, one per line."""
        return MultilingualText.of(
            self.languages, lambda language: self.translator.translate(f"{DOMAIN}.{key}", language, **variables)
        ).plain_text()


def register_commands(registrar: SlackCommandRegistrar) -> None:
    """Register ``/sre rotations`` commands."""

    def wording(services: Any, payload: CommandPayload) -> Wording:
        languages = services.get(LanguagePolicy).reply_languages(payload.user_locale)
        return Wording(services.get(Translator), languages)

    def dispatch_help(payload: CommandPayload) -> CommandResponse:
        with registrar.service_scopes.create_scope() as services:
            return handle_rotations_help(payload, wording(services, payload))

    def dispatch_view(payload: CommandPayload, parsed_args: dict[str, Any]) -> CommandResponse:
        with registrar.service_scopes.create_scope() as services:
            return handle_view_command(
                payload, parsed_args, registrar.reply, build_oncall_lookup(services), wording(services, payload)
            )

    def dispatch_swap(payload: CommandPayload, parsed_args: dict[str, Any]) -> CommandResponse:
        with registrar.service_scopes.create_scope() as services:
            return handle_swap_command(payload, parsed_args, build_rotation_desk(services), wording(services, payload))

    def dispatch_timeoff_help(payload: CommandPayload) -> CommandResponse:
        with registrar.service_scopes.create_scope() as services:
            return handle_timeoff_help(payload, wording(services, payload))

    def dispatch_timeoff_add(payload: CommandPayload, parsed_args: dict[str, Any]) -> CommandResponse:
        with registrar.service_scopes.create_scope() as services:
            return handle_timeoff_add(payload, parsed_args, build_rotation_desk(services), wording(services, payload))

    def dispatch_timeoff_list(payload: CommandPayload) -> CommandResponse:
        with registrar.service_scopes.create_scope() as services:
            return handle_timeoff_list(payload, build_rotation_desk(services), wording(services, payload))

    def dispatch_timeoff_remove(payload: CommandPayload, parsed_args: dict[str, Any]) -> CommandResponse:
        with registrar.service_scopes.create_scope() as services:
            return handle_timeoff_remove(payload, parsed_args, build_rotation_desk(services), wording(services, payload))

    handle_argument = Argument(
        name="usergroup_handle", type=ArgumentType.STRING, required=True, description_key=f"{DOMAIN}.argument.usergroup_handle"
    )

    def day(name: str) -> Argument:
        return Argument(name=name, type=ArgumentType.STRING, required=True, description_key=f"{DOMAIN}.argument.{name}")

    registrar.register_command(
        command="rotations", handler=dispatch_help, parent="sre", description_key=f"{DOMAIN}.command.rotations.description"
    )
    registrar.register_command(
        command="view",
        handler=dispatch_view,
        parent="sre.rotations",
        description_key=f"{DOMAIN}.command.view.description",
        usage_hint="<usergroup-handle>",
        arguments=[handle_argument],
    )
    registrar.register_command(
        command="swap",
        handler=dispatch_swap,
        parent="sre.rotations",
        description_key=f"{DOMAIN}.command.swap.description",
        usage_hint="<usergroup-handle> <YYYY-MM-DD> <@person>",
        arguments=[
            handle_argument,
            day("day"),
            Argument(name="person", type=ArgumentType.STRING, required=True, description_key=f"{DOMAIN}.argument.person"),
        ],
    )
    registrar.register_command(
        command="timeoff",
        handler=dispatch_timeoff_help,
        parent="sre.rotations",
        description_key=f"{DOMAIN}.command.timeoff.description",
    )
    registrar.register_command(
        command="add",
        handler=dispatch_timeoff_add,
        parent="sre.rotations.timeoff",
        description_key=f"{DOMAIN}.command.timeoff_add.description",
        usage_hint="<YYYY-MM-DD> <YYYY-MM-DD>",
        arguments=[day("first_day"), day("last_day")],
    )
    registrar.register_command(
        command="list",
        handler=dispatch_timeoff_list,
        parent="sre.rotations.timeoff",
        description_key=f"{DOMAIN}.command.timeoff_list.description",
    )
    registrar.register_command(
        command="remove",
        handler=dispatch_timeoff_remove,
        parent="sre.rotations.timeoff",
        description_key=f"{DOMAIN}.command.timeoff_remove.description",
        usage_hint="<YYYY-MM-DD> <YYYY-MM-DD>",
        arguments=[day("first_day"), day("last_day")],
    )


def handle_rotations_help(_: CommandPayload, wording: Wording) -> CommandResponse:
    """Return the user-rotations command list."""
    lines = (
        wording.reply("help.intro", readme=README_URL),
        "",
        wording.reply("help.commands"),
        "",
        wording.reply("help.help"),
        wording.reply("help.view"),
        wording.reply("help.swap"),
        wording.reply("help.timeoff"),
    )
    return _reply("\n".join(lines))


def handle_timeoff_help(_: CommandPayload, wording: Wording) -> CommandResponse:
    """Return the time-off command list."""
    return _reply(
        "\n".join((wording.reply("help.timeoff_add"), wording.reply("help.timeoff_list"), wording.reply("help.timeoff_remove")))
    )


def handle_view_command(
    payload: CommandPayload,
    parsed_args: dict[str, Any],
    reply: SlackReplySender,
    lookup: OnCallLookup,
    wording: Wording,
) -> CommandResponse:
    """Open a modal showing the selected rotation's active shift and those of the next 12 weeks."""
    handle = str(parsed_args["usergroup_handle"])
    result = asyncio.run(lookup.get_schedule(ScheduleReference(ROTATIONS, handle)))
    if result.status is OperationStatus.NOT_FOUND:
        return _reply(wording.reply("reply.not_found", handle=handle))
    if not result.is_success or result.data is None:
        logger.warning(
            "user_rotations_view_lookup_failed", usergroup_handle=handle, error=result.message, error_code=result.error_code
        )
        return _reply(wording.reply("reply.unavailable"))

    trigger_id = str(payload.platform_metadata.get("trigger_id", ""))
    if not trigger_id:
        return _reply(wording.reply("reply.unavailable"))

    view = _modal(result.data.rotations[0], result.data.shifts, wording)
    opened = reply.open_view(trigger_id=trigger_id, view=view)
    if not opened.is_success:
        logger.warning(
            "user_rotations_view_open_failed",
            usergroup_handle=handle,
            error=opened.message,
            error_code=opened.error_code,
        )
        return _reply(wording.reply("reply.unavailable"))
    return CommandResponse(message="", ephemeral=True)


def handle_swap_command(
    payload: CommandPayload, parsed_args: dict[str, Any], desk: RotationDesk, wording: Wording, *, now: datetime | None = None
) -> CommandResponse:
    """Swap the shift holding the given day to the named person, or undo a swap by naming the scheduled member."""
    handle = str(parsed_args["usergroup_handle"])
    day = _date(parsed_args["day"])
    person = _user(str(parsed_args["person"]))
    caller = _caller(payload)
    if day is None:
        return _reply(wording.reply("reply.bad_date"))
    if person is None:
        return _reply(wording.reply("reply.bad_person"))
    if caller is None:
        return _reply(wording.reply("reply.unavailable"))
    rotation = desk.admin.rotation(handle)
    shift = desk.admin.shift_holding(handle, day)
    if rotation is None or shift is None:
        return _reply(wording.reply("reply.not_found", handle=handle))
    start_day = shift_day(rotation, shift)
    moment = now or datetime.now(UTC)
    in_progress = shift.start <= moment < shift.end
    scheduled = shift.person.account.account_id if shift.person.account is not None else None

    if person == scheduled and not in_progress:
        live = asyncio.run(desk.admin.swap_of(handle, start_day))
        if live.is_success and live.data is None:
            return _reply(wording.reply("reply.swap.already", person=f"<@{person}>"))
        undone = asyncio.run(desk.cancel(caller, handle, start_day))
        if not undone.is_success or undone.data is None:
            return _refused(undone, wording, handle)
        return _reply(
            _with_missed(
                wording.reply("reply.swap.cancelled", person=f"<@{person}>", **_bounds(shift)), undone.data.missed, wording
            )
        )

    done = asyncio.run(desk.swap(caller, handle, start_day, person))
    if not done.is_success or done.data is None:
        return _refused(done, wording, handle)
    key = "reply.swap.from_now" if in_progress else "reply.swap.done"
    return _reply(_with_missed(wording.reply(key, person=f"<@{person}>", **_bounds(shift)), done.data.missed, wording))


def handle_timeoff_add(
    payload: CommandPayload, parsed_args: dict[str, Any], desk: RotationDesk, wording: Wording
) -> CommandResponse:
    """Declare the caller away from the first day to the last, both included."""
    caller = _caller(payload)
    first, last = _date(parsed_args["first_day"]), _date(parsed_args["last_day"])
    if first is None or last is None:
        return _reply(wording.reply("reply.bad_date"))
    if first > last:
        return _reply(wording.reply("reply.bad_range"))
    if caller is None:
        return _reply(wording.reply("reply.unavailable"))
    added = asyncio.run(desk.add_time_off(caller, payload.user_id, first, last))
    if not added.is_success:
        return _refused(added, wording, None)
    return _reply(wording.reply("reply.timeoff.added", first=first.isoformat(), last=last.isoformat()))


def handle_timeoff_list(payload: CommandPayload, desk: RotationDesk, wording: Wording) -> CommandResponse:
    """List the caller's declared time off by its dates."""
    listed = asyncio.run(desk.list_time_off(payload.user_id))
    if not listed.is_success:
        return _refused(listed, wording, None)
    ranges = sorted((version.item.first_day, version.item.last_day) for version in listed.data or () if version.item is not None)
    if not ranges:
        return _reply(wording.reply("reply.timeoff.none"))
    lines = [wording.reply("reply.timeoff.list")]
    lines.extend(f"• {first.isoformat()} – {last.isoformat()}" for first, last in ranges)
    return _reply("\n".join(lines))


def handle_timeoff_remove(
    payload: CommandPayload, parsed_args: dict[str, Any], desk: RotationDesk, wording: Wording
) -> CommandResponse:
    """Remove the caller's time off with exactly these first and last days."""
    caller = _caller(payload)
    first, last = _date(parsed_args["first_day"]), _date(parsed_args["last_day"])
    if first is None or last is None:
        return _reply(wording.reply("reply.bad_date"))
    if caller is None:
        return _reply(wording.reply("reply.unavailable"))
    listed = asyncio.run(desk.list_time_off(payload.user_id))
    if not listed.is_success:
        return _refused(listed, wording, None)
    match = next(
        (
            version
            for version in listed.data or ()
            if version.item is not None and (version.item.first_day, version.item.last_day) == (first, last)
        ),
        None,
    )
    if match is None:
        return _reply(wording.reply("reply.timeoff.not_found", first=first.isoformat(), last=last.isoformat()))
    removed = asyncio.run(desk.remove_time_off(caller, match.key.item_id))
    if not removed.is_success:
        return _refused(removed, wording, None)
    return _reply(wording.reply("reply.timeoff.removed", first=first.isoformat(), last=last.isoformat()))


def _refused(result: OperationResult[Any], wording: Wording, handle: str | None) -> CommandResponse:
    """A refusal in the reader's words: the rule refused, who may act, a change meanwhile, or unavailable."""
    refusal = RotationRefusal.of(result.message) if result.error_code == ErrorCode.INVALID_STATE else None
    if refusal is not None:
        return _reply(wording.reply(f"refusal.{refusal.name.lower()}"))
    if result.error_code == ErrorCode.PERMISSION_DENIED:
        return _reply(wording.reply("reply.denied"))
    if result.error_code in (ErrorCode.PRECONDITION_FAILED, ErrorCode.WRITE_CONFLICT):
        return _reply(wording.reply("reply.changed"))
    if result.status is OperationStatus.NOT_FOUND and handle is not None:
        return _reply(wording.reply("reply.not_found", handle=handle))
    logger.warning("user_rotations_change_failed", status=result.status, error_code=result.error_code)
    return _reply(wording.reply("reply.unavailable"))


def _with_missed(text: str, missed: Sequence[str], wording: Wording) -> str:
    if not missed:
        return text
    return f"{text}\n{wording.reply('reply.dm_missed', people=', '.join(f'<@{user}>' for user in missed))}"


def _bounds(shift: Shift) -> dict[str, str]:
    return {"start": date_token(shift.start), "end": date_token(shift.end)}


def _caller(payload: CommandPayload) -> AuditCaller | None:
    """The Slack user of the command, issued by the command's workspace; ``None`` when Slack named no team."""
    team = payload.platform_metadata.get("team_id")
    if not isinstance(team, str) or not team:
        return None
    return AuditCaller(actor=slack_actor_reference(team_id=team, user_id=payload.user_id), surface=AuditSurface.CHAT)


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _user(value: str) -> str | None:
    matched = _USER.fullmatch(value.strip())
    if matched is None:
        return None
    return matched.group(1) or matched.group(2)


def _reply(message: str) -> CommandResponse:
    return CommandResponse(message=message, ephemeral=True)


def _modal(rotation: Rotation, shifts: Sequence[Shift], wording: Wording) -> dict[str, Any]:
    """One section block per shift: Slack holds a section's text to 3000 characters, a modal to 100 blocks."""
    return {
        "type": "modal",
        "title": {"type": "plain_text", "text": wording.view("view.title")},
        "close": {"type": "plain_text", "text": wording.view("view.close")},
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": _shift_text(rotation, shift, wording)}} for shift in shifts
        ],
    }


def _shift_text(rotation: Rotation, shift: Shift, wording: Wording) -> str:
    line = f"{mention(shift.person)} | {date_token(shift.start)} - {date_token(shift.end)}"
    if shift.swapped_from is not None:
        line += f" {wording.view('view.swapped')}"
    if shift.needs_attention:
        line += f" {wording.view('view.needs_attention')}"
    hours = hours_text(rotation, shift, wording.view)
    return line if hours is None else f"{line}\n{hours}"
