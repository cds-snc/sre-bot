"""Self-managed rotations source: weekly rotations read from one JSON file each.

``RotationFile`` is the untrusted-file boundary (the keys of the existing rotation files,
``slack-usergroup-*`` aliases included, are kept so the files move unchanged); it maps to the
neutral ``Schedule``. Each member is a platform account, ``Account("slack", None, <member id>)``.
A file names its ``purpose`` (``on_call``, or ``point_of_contact``, never invited as on-call), its
IANA ``time_zone`` and its ``rotation_start`` as local time in that zone (as
RFC 5545 pairs a local DTSTART with a TZID), so shifts start at that local time year-round.
An optional ``coverage`` (weekdays ``mon``..``sun``, local ``start`` and ``end``) narrows each shift
to working hours read in each member's zone; a member is a Slack id, or ``{"id", "time_zone"}``
when their zone is not the rotation's, and one person has one zone.
``load_rotation_schedules`` fails at load on an invalid file, naming it, so a bad file stops boot
instead of surfacing at the first lookup.
"""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, time
from importlib.resources import files
from importlib.resources.abc import Traversable
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from pydantic_core import InitErrorDetails

from capabilities.oncall.domain import (
    ROTATIONS,
    SLACK_PLATFORM,
    Account,
    Coverage,
    HandoverPost,
    OnCallPerson,
    Override,
    Rotation,
    Schedule,
    SchedulePurpose,
    ScheduleReference,
    apply_overrides,
    coverage_resumes,
    on_duty,
    shift_windows,
)
from capabilities.oncall.interfaces import OverrideReader, ScheduleSource
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus

ROTATIONS_DIRECTORY = "rotation_files"
_HANDLE_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]*")
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
# A Slack conversation id: public (C) or private (G) channel; never a name, which can change.
_CHANNEL_PATTERN = r"^[CG][A-Z0-9]{8,}$"
type WeekdayName = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _iana_zone(value: str, field: str) -> str:
    """Accept an IANA Area/Location name or ``UTC``; refuse fixed offsets (``Etc/GMT+5``) and legacy names (``EST``)."""
    message = f"{field} must be an IANA time zone name of a place, such as America/Toronto, or UTC, got {value!r}"
    if value != "UTC" and ("/" not in value or value.startswith("Etc/")):
        raise ValueError(message)
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError, ValueError:
        raise ValueError(message) from None
    return value


class CoverageFile(BaseModel):
    """The hours a rotation covers, local in each member's zone."""

    model_config = ConfigDict(extra="forbid")

    weekdays: list[WeekdayName] = Field(min_length=1, description="Covered days, mon to sun.")
    start: time = Field(description="Local start of each covered day, such as 09:00.")
    end: time = Field(description="Local end of each covered day, after start, such as 17:00.")

    @field_validator("weekdays")
    @classmethod
    def _weekdays_once(cls, value: list[WeekdayName]) -> list[WeekdayName]:
        if len(set(value)) != len(value):
            raise ValueError("weekdays lists a day more than once")
        return value

    @field_validator("start", "end")
    @classmethod
    def _time_is_local(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("coverage times are local in each member's zone; remove the UTC offset")
        return value

    @model_validator(mode="after")
    def _start_before_end(self) -> CoverageFile:
        if self.start >= self.end:
            raise ValueError("coverage needs its start before its end")
        return self

    def to_coverage(self) -> Coverage:
        """The domain coverage, weekdays as ISO numbers."""
        return Coverage(weekdays=frozenset(_WEEKDAYS.index(day) + 1 for day in self.weekdays), start=self.start, end=self.end)


logger = structlog.get_logger()


class MemberFile(BaseModel):
    """A member whose zone is not the rotation's."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, description="The member's Slack user id.")
    time_zone: str = Field(description="The member's IANA time zone, the name of their city, never an offset.")

    @field_validator("time_zone")
    @classmethod
    def _zone_known(cls, value: str) -> str:
        return _iana_zone(value, "time_zone")


class AnnouncementFile(BaseModel):
    """The post at each handover: the channel it goes to, and whether it is on."""

    model_config = ConfigDict(extra="forbid")

    channel: str = Field(
        pattern=_CHANNEL_PATTERN, description="The Slack channel id (C... or G...) of the rotation's team, never its name."
    )
    enabled: bool = Field(default=True, description="Whether the handover post is sent; false stops it.")

    def to_post(self) -> HandoverPost:
        """The domain value."""
        return HandoverPost(channel_id=self.channel, enabled=self.enabled)


class RotationFile(BaseModel):
    """One weekly, self-managed rotation as written in its JSON file."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    handle: str = Field(alias="slack-usergroup-handle", min_length=1, description="The rotation's identifier, Slack-handle-safe.")
    name: str = Field(alias="slack-usergroup-name", min_length=1, description="The rotation's display name.")
    members: list[str | MemberFile] = Field(
        min_length=1, description="Slack user ids in shift order, or {id, time_zone} for a member in another zone."
    )
    rotation_type: Literal["weekly"] = "weekly"
    weeks_per_shift: int = Field(default=1, ge=1, description="Weeks each member stays on call.")
    purpose: SchedulePurpose = Field(description="on_call, or point_of_contact (never invited as on-call).")
    time_zone: str = Field(description="IANA time zone the rotation's shifts start in, such as America/Toronto.")
    rotation_start: datetime = Field(description="Start of the first shift, local time in time_zone, without a UTC offset.")
    coverage: CoverageFile | None = Field(default=None, description="Covered weekdays and hours; every hour when absent.")
    announcement: AnnouncementFile | None = Field(
        default=None, description="Post who holds the shift in a channel at each handover; no post when absent."
    )

    @field_validator("handle")
    @classmethod
    def _handle_safe(cls, value: str) -> str:
        if not _HANDLE_PATTERN.fullmatch(value):
            raise ValueError("slack-usergroup-handle must be Slack-handle-safe")
        return value

    @field_validator("members")
    @classmethod
    def _members_not_blank(cls, value: list[str | MemberFile]) -> list[str | MemberFile]:
        if any(not _member_id(member).strip() for member in value):
            raise ValueError("members must not contain blank Slack user IDs")
        return value

    @field_validator("time_zone")
    @classmethod
    def _zone_known(cls, value: str) -> str:
        return _iana_zone(value, "time_zone")

    @field_validator("rotation_start")
    @classmethod
    def _start_is_local(cls, value: datetime) -> datetime:
        if value.tzinfo is not None:
            raise ValueError("rotation_start is local time in time_zone; remove the UTC offset")
        return value

    @model_validator(mode="after")
    def _one_zone_per_person(self) -> RotationFile:
        zones = self._member_zones()
        for member in self.members:
            member_id = _member_id(member)
            zone = member.time_zone if isinstance(member, MemberFile) else self.time_zone
            if zones.get(member_id, zone) != zone:
                raise ValueError(f"member {member_id} is given more than one time zone")
        return self

    def _member_zones(self) -> dict[str, str]:
        """Each member's zone as the file names it; a bare id takes none here."""
        return {member.id: member.time_zone for member in self.members if isinstance(member, MemberFile)}

    def to_schedule(self) -> Schedule:
        """Map the file to its schedule: the handle is the reference id, the name the schedule's name."""
        people = {member_id: _slack_person(member_id) for member_id in dict.fromkeys(map(_member_id, self.members))}
        rotation = Rotation(
            name=self.name,
            members=tuple(people[_member_id(member)] for member in self.members),
            weeks_per_shift=self.weeks_per_shift,
            start=self.rotation_start.replace(tzinfo=ZoneInfo(self.time_zone)),
            coverage=None if self.coverage is None else self.coverage.to_coverage(),
            member_zones=tuple(
                (people[member_id], ZoneInfo(zone)) for member_id, zone in self._member_zones().items() if zone != self.time_zone
            ),
        )
        return Schedule(ScheduleReference(ROTATIONS, self.handle), self.name, (rotation,), (), purpose=self.purpose)


def _member_id(member: str | MemberFile) -> str:
    return member.id if isinstance(member, MemberFile) else member


def _slack_person(member_id: str) -> OnCallPerson:
    return OnCallPerson(email=None, account=Account(SLACK_PLATFORM, None, member_id))


def load_rotation_schedules(directory: Traversable | None = None) -> tuple[Schedule, ...]:
    """Load and validate every rotation file of ``directory`` and map each to its schedule (``load_rotation_files``)."""
    return tuple(file.to_schedule() for file in load_rotation_files(directory))


def handover_posts(rotation_files: tuple[RotationFile, ...]) -> dict[str, HandoverPost]:
    """The handover post of each rotation that has one, by handle."""
    return {file.handle: file.announcement.to_post() for file in rotation_files if file.announcement is not None}


def load_rotation_files(directory: Traversable | None = None) -> tuple[RotationFile, ...]:
    """Load and validate every ``*.json`` rotation file of ``directory``, sorted by file name.

    ``directory`` defaults to ``rotation_files/`` beside this module; an absent directory is no rotations.

    Raises:
        ValueError: A file is not valid JSON, or two files share a handle.
        pydantic.ValidationError: A file does not match ``RotationFile``; the error's title is the
            file (``rotation_files/<name>``), so boot's ``plugin_boot_failed`` names it with the field.
    """
    directory = directory or files("capabilities.oncall.adapters").joinpath(ROTATIONS_DIRECTORY)
    if not directory.is_dir():
        return ()
    parsed: list[RotationFile] = []
    for resource in sorted(directory.iterdir(), key=lambda entry: entry.name):
        if not resource.is_file() or not resource.name.endswith(".json"):
            continue
        try:
            payload = json.loads(resource.read_text())
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in {ROTATIONS_DIRECTORY}/{resource.name}: {exc}") from exc
        try:
            parsed.append(RotationFile.model_validate(payload))
        except ValidationError as exc:
            raise ValidationError.from_exception_data(f"{ROTATIONS_DIRECTORY}/{resource.name}", _line_errors(exc)) from exc
    handles = [file.handle for file in parsed]
    duplicates = sorted({handle for handle in handles if handles.count(handle) > 1})
    if duplicates:
        raise ValueError(f"duplicate slack-usergroup-handle values: {duplicates}")
    return tuple(parsed)


def _line_errors(error: ValidationError) -> list[InitErrorDetails]:
    """The errors of ``error`` in the shape ``from_exception_data`` takes, to re-raise them under the file's name."""
    details: list[InitErrorDetails] = []
    for detail in error.errors(include_url=False):
        line: InitErrorDetails = {"type": detail["type"], "loc": detail["loc"], "input": detail["input"]}
        if "ctx" in detail:
            line["ctx"] = detail["ctx"]
        details.append(line)
    return details


def _now() -> datetime:
    return datetime.now(UTC)


class RotationsSource(ScheduleSource):
    """``ScheduleSource`` over the loaded rotations, with stored overrides applied when a reader is given.

    Providers give a reader only when [oncall] managed_overrides is on. A reader that fails answers
    the computed rotation, so a store outage never empties a group; an override naming someone no
    longer on the roster is not applied and is logged, with the handle and the shift date only.
    """

    def __init__(
        self,
        schedules: tuple[Schedule, ...],
        *,
        clock: Callable[[], datetime] = _now,
        overrides: OverrideReader | None = None,
    ) -> None:
        self._schedules = {schedule.reference.id: schedule for schedule in schedules}
        self._clock = clock
        self._reader = overrides

    async def on_call_now(
        self, reference: ScheduleReference, *, rotation: str | None = None
    ) -> OperationResult[tuple[OnCallPerson, ...]]:
        """Return the member covered now, none outside coverage hours; ``rotation`` is ignored, a rotations schedule has one."""
        schedule = self._schedules.get(reference.id)
        if schedule is None:
            return _not_found(reference)
        overrides = await self._overrides(schedule)
        person = on_duty(schedule.rotations[0], self._clock(), overrides)
        return OperationResult.success(() if person is None else (person,))

    async def coverage_resumes(self, reference: ScheduleReference) -> OperationResult[datetime | None]:
        """Return when coverage starts again, ``None`` while covered or for a rotation without coverage hours."""
        schedule = self._schedules.get(reference.id)
        if schedule is None:
            return _not_found(reference)
        overrides = await self._overrides(schedule)
        return OperationResult.success(coverage_resumes(schedule.rotations[0], self._clock(), overrides))

    async def get_schedule(self, reference: ScheduleReference, *, horizon_weeks: int = 12) -> OperationResult[Schedule]:
        """Return the schedule with the active shift and those starting within the horizon, swaps applied."""
        schedule = self._schedules.get(reference.id)
        if schedule is None:
            return _not_found(reference)
        rotation = schedule.rotations[0]
        shifts = shift_windows(rotation, self._clock(), horizon_weeks)
        return OperationResult.success(
            replace(schedule, shifts=apply_overrides(rotation, shifts, await self._overrides(schedule)))
        )

    async def _overrides(self, schedule: Schedule) -> Mapping[date, Override]:
        if self._reader is None:
            return {}
        handle = schedule.reference.id
        read = await self._reader.overrides(handle)
        if not read.is_success:
            logger.warning("oncall_overrides_unavailable", rotation=handle, status=read.status, error_code=read.error_code)
            return {}
        overrides = read.data or {}
        rotation = schedule.rotations[0]
        for override in overrides.values():
            if any(handover.person not in rotation.members for handover in override.handovers):
                logger.warning("oncall_override_member_not_on_roster", rotation=handle, shift=override.shift.isoformat())
        return overrides

    async def schedule_purpose(self, reference: ScheduleReference) -> OperationResult[SchedulePurpose]:
        """Return the purpose the rotation's file states."""
        schedule = self._schedules.get(reference.id)
        if schedule is None:
            return _not_found(reference)
        return OperationResult.success(schedule.purpose)

    async def list_schedules(self) -> OperationResult[tuple[ScheduleReference, ...]]:
        """Return the reference of every loaded rotation."""
        return OperationResult.success(tuple(schedule.reference for schedule in self._schedules.values()))


def _not_found[T](reference: ScheduleReference) -> OperationResult[T]:
    return OperationResult.error(OperationStatus.NOT_FOUND, f"no rotation {reference.id!r}", ErrorCode.NOT_FOUND)
