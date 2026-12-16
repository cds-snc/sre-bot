"""Slack entry points of the on-call capability: ``/sre rotations`` over the self-managed rotations.

The one case where a capability has entry points (decisions/oncall.md). Each handler makes one
lookup call; the sync Bolt edge bridges it with one ``asyncio.run``. Every string comes from the
capability's catalogue (decisions/i18n.md): the modal in the opener's language, the replies in the
languages of a direct reply. A shift's start and end are Slack date tokens, which each reader sees
in their own time; a member's coverage hours are their own, written in their zone (G2).
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import structlog

from capabilities.oncall.api import (
    ROTATIONS,
    OnCallLookup,
    OnCallPerson,
    Rotation,
    ScheduleReference,
    Shift,
    get_oncall_lookup,
)
from capabilities.oncall.domain import coverage_window, member_zone
from contracts.i18n.translator import Translator
from contracts.languages import LanguagePolicy, MultilingualText
from contracts.operations.status import OperationStatus
from contracts.slack.models import Argument, ArgumentType, CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender

logger = structlog.get_logger()

README_URL = "https://github.com/cds-snc/sre-bot/blob/main/app/capabilities/oncall/README.md"
SLACK_PLATFORM = "slack"
DOMAIN = "oncall"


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

    def wording(payload: CommandPayload) -> Wording:
        with registrar.service_scopes.create_scope() as services:
            languages = services.get(LanguagePolicy).reply_languages(payload.user_locale)
            return Wording(services.get(Translator), languages)

    def dispatch_help(payload: CommandPayload) -> CommandResponse:
        return handle_rotations_help(payload, wording(payload))

    def dispatch_view(payload: CommandPayload, parsed_args: dict[str, Any]) -> CommandResponse:
        return handle_view_command(payload, parsed_args, registrar.reply, get_oncall_lookup(), wording(payload))

    registrar.register_command(
        command="rotations",
        handler=dispatch_help,
        parent="sre",
        description_key=f"{DOMAIN}.command.rotations.description",
    )
    registrar.register_command(
        command="view",
        handler=dispatch_view,
        parent="sre.rotations",
        description_key=f"{DOMAIN}.command.view.description",
        usage_hint="<usergroup-handle>",
        arguments=[
            Argument(
                name="usergroup_handle",
                type=ArgumentType.STRING,
                required=True,
                description_key=f"{DOMAIN}.argument.usergroup_handle",
            )
        ],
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
    )
    return CommandResponse(message="\n".join(lines), ephemeral=True)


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
        return CommandResponse(message=wording.reply("reply.not_found", handle=handle), ephemeral=True)
    if not result.is_success or result.data is None:
        logger.warning(
            "user_rotations_view_lookup_failed", usergroup_handle=handle, error=result.message, error_code=result.error_code
        )
        return CommandResponse(message=wording.reply("reply.unavailable"), ephemeral=True)

    trigger_id = str(payload.platform_metadata.get("trigger_id", ""))
    if not trigger_id:
        return CommandResponse(message=wording.reply("reply.unavailable"), ephemeral=True)

    view = _modal(result.data.rotations[0], result.data.shifts, wording)
    opened = reply.open_view(trigger_id=trigger_id, view=view)
    if not opened.is_success:
        logger.warning(
            "user_rotations_view_open_failed",
            usergroup_handle=handle,
            error=opened.message,
            error_code=opened.error_code,
        )
        return CommandResponse(message=wording.reply("reply.unavailable"), ephemeral=True)
    return CommandResponse(message="", ephemeral=True)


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
    line = f"{_mention(shift.person)} | {_format_datetime(shift.start)} - {_format_datetime(shift.end)}"
    hours = _hours_text(rotation, shift, wording)
    return line if hours is None else f"{line}\n{hours}"


def _hours_text(rotation: Rotation, shift: Shift, wording: Wording) -> str | None:
    """The member's covered weekdays and hours in their zone, with the abbreviation of the shift's first covered day."""
    coverage = rotation.coverage
    if coverage is None:
        return None
    window = coverage_window(rotation, shift)
    first = window[0] if window is not None else shift.start.astimezone(member_zone(rotation, shift.person))
    return wording.view(
        "view.hours",
        weekdays=_weekdays_text(coverage.weekdays, wording),
        start=coverage.start.strftime("%H:%M"),
        end=coverage.end.strftime("%H:%M"),
        zone=first.tzname() or "",
    )


def _weekdays_text(weekdays: frozenset[int], wording: Wording) -> str:
    """ISO weekdays as short names; three or more consecutive days are written as a range."""
    runs: list[list[int]] = []
    for day in sorted(weekdays):
        if runs and runs[-1][-1] == day - 1:
            runs[-1].append(day)
        else:
            runs.append([day])
    parts: list[str] = []
    for run in runs:
        names = [wording.view(f"time.weekday_short.{day}") for day in run]
        if len(run) >= 3:
            parts.append(wording.view("time.weekday_range", first=names[0], last=names[-1]))
        else:
            parts.extend(names)
    return ", ".join(parts)


def _mention(person: OnCallPerson) -> str:
    if person.account is not None and person.account.platform == SLACK_PLATFORM:
        return f"<@{person.account.account_id}>"
    return person.email or "unknown"


def _format_datetime(value: datetime) -> str:
    fallback = value.strftime("%Y-%m-%d %H:%M %Z")
    return f"<!date^{int(value.timestamp())}^{{date_short}} {{time}}|{fallback}>"
