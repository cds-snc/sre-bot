"""Rotation overrides and declared time off: the on-call capability's two managed kinds and their store.

Both are managed content (decisions/managed-content.md, decisions/oncall.md): every change goes
through a ``ManagedWriter``, which checks the ``oncall.rotation.manage`` permission or the kind's
self-service object check, validates, runs the kind's set check, appends a version and audits.

- ``rotation-overrides``: one item per shift, scoped by the rotation's handle and keyed by the
  shift's local start date. A future shift is swapped whole; on the shift in progress a swap
  applies from the time it is made, and removing it is refused (swap back instead), so the part
  already worked never changes. Each rotation gets its own kind value, since the set check sees
  only the items of one scope. An override expires ``retention_days`` after its shift ends.
- ``time-off``: a member's inclusive date range, no reason, in one fixed scope under a generated
  id. It expires when the shift holding its last day ends, read in the member's zone. Time off is
  never applied to who is on duty: the availability conflict check reads it (decisions/oncall.md).

People are stored by their Slack key (issuer ``slack:<team id>``, the user id as given), never in
an item key, until person ids exist (decisions/people-and-accounts.md Migration).
"""

from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from typing import Any, Self
from uuid import uuid4

from capabilities.audit.api import AuditCaller
from capabilities.managed_content.api import (
    ExpiresAt,
    ItemKey,
    ItemVersion,
    ManagedKind,
    ManagedWriter,
    ObjectAccess,
)
from capabilities.oncall.domain import (
    MANAGE_PERMISSION,
    SLACK_PLATFORM,
    Account,
    Handover,
    OnCallPerson,
    Override,
    Rotation,
    Shift,
    member_zone,
    shift_at,
    shift_on,
)
from capabilities.oncall.schemas import SLACK_ISSUER_PREFIX, PersonKey, RotationOverride, TimeOff
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference

OWNER = "oncall"
OVERRIDES_KIND = "rotation-overrides"
TIME_OFF_KIND = "time-off"
TIME_OFF_SCOPE = "members"

type Clock = Callable[[], datetime]


class RotationRefusal(StrEnum):
    """Why a swap or a time off is refused for every caller: the value is the sentence an API problem shows.

    Surfaces that answer in the reader's language translate the member's name; the writer carries
    the value as the refusal's message (``INVALID_STATE``).
    """

    NO_SUCH_SHIFT = "no shift of this rotation starts on that day"
    SHIFT_OVER = "the shift is over; a past shift never changes"
    SWAP_BACK_INSTEAD = "the shift has started; swap back to the scheduled member instead of removing the swap"
    SHIFT_MISMATCH = "the override's shift does not match its id"
    NOT_ON_ROTATION = "the substitute is not on this rotation"
    WHOLE_SHIFT = "a future shift is swapped whole"
    FROM_NOW = "a swap of the shift in progress applies from the time it is made"
    MEMBER_ON_NO_ROTATION = "the member is on no rotation"
    TIME_OFF_ENDED = "the time off has already ended"

    @classmethod
    def of(cls, message: str | None) -> Self | None:
        """The refusal a writer's message carries, or ``None`` for any other message."""
        try:
            return cls(message) if message is not None else None
        except ValueError:
            return None


def roster_member(rotation: Rotation, person: PersonKey, workspace: str | None) -> OnCallPerson | None:
    """The roster member ``person`` is, or ``None``; rotation files name Slack users of the configured workspace only.

    ``workspace`` is ``slack:<team id>`` of the configured Slack tenant; without one nobody matches,
    since a Slack user id is unique only within its workspace.
    """
    if workspace is None or person.issuer != workspace:
        return None
    for member in rotation.members:
        account = member.account
        if account is not None and account.platform == SLACK_PLATFORM and account.account_id == person.subject:
            return member
    return None


def to_override(rotation: Rotation, item: RotationOverride, workspace: str | None) -> Override:
    """The domain override; a person no longer on the roster stays an outsider, so their handover is flagged, not applied."""
    return Override(
        shift=item.shift,
        handovers=tuple(
            Handover(at=handover.at, person=_person(rotation, handover.to, workspace)) for handover in item.handovers
        ),
    )


def _person(rotation: Rotation, person: PersonKey, workspace: str | None) -> OnCallPerson:
    member = roster_member(rotation, person, workspace)
    if member is not None:
        return member
    return OnCallPerson(
        email=None, account=Account(SLACK_PLATFORM, person.issuer.removeprefix(SLACK_ISSUER_PREFIX), person.subject)
    )


def _is(actor: ActorReference, person: OnCallPerson, workspace: str | None) -> bool:
    account = person.account
    return (
        actor.kind is ActorKind.USER
        and workspace is not None
        and actor.issuer == workspace
        and account is not None
        and account.platform == SLACK_PLATFORM
        and actor.subject == account.account_id
    )


def _names(key: PersonKey, person: OnCallPerson, workspace: str | None) -> bool:
    account = person.account
    return (
        workspace is not None
        and key.issuer == workspace
        and account is not None
        and account.platform == SLACK_PLATFORM
        and key.subject == account.account_id
    )


def _shift_of(rotation: Rotation, item_id: str) -> Shift | None:
    try:
        return shift_on(rotation, date.fromisoformat(item_id))
    except ValueError:
        return None


def override_kind(
    rotation: Rotation, *, clock: Clock, retention_days: int, workspace: str | None
) -> ManagedKind[RotationOverride]:
    """The rotation-overrides kind for one rotation: its checks and expiry read that rotation's shifts."""
    retention = timedelta(days=retention_days)

    async def set_check(items: Mapping[str, RotationOverride], changed: str) -> str | None:
        shift = _shift_of(rotation, changed)
        if shift is None:
            return RotationRefusal.NO_SUCH_SHIFT
        now = clock()
        if shift.end <= now:
            return RotationRefusal.SHIFT_OVER
        started = shift.start <= now
        item = items.get(changed)
        if item is None:
            return RotationRefusal.SWAP_BACK_INSTEAD if started else None
        if item.shift.isoformat() != changed:
            return RotationRefusal.SHIFT_MISMATCH
        if roster_member(rotation, item.last, workspace) is None:
            return RotationRefusal.NOT_ON_ROTATION
        last_at = item.handovers[-1].at
        if not started and (len(item.handovers) != 1 or last_at is not None):
            return RotationRefusal.WHOLE_SHIFT
        timed = [handover.at for handover in item.handovers if handover.at is not None]
        if started and (last_at is None or not all(shift.start < at < shift.end for at in timed)):
            return RotationRefusal.FROM_NOW
        return None

    async def object_check(
        actor: ActorReference, key: ItemKey, current: RotationOverride | None, proposed: RotationOverride | None
    ) -> ObjectAccess:
        """The scheduled member; the current substitute keeping it, cancelling it or handing it back to them."""
        shift = _shift_of(rotation, key.item_id)
        if shift is not None and _is(actor, shift.person, workspace):
            return ObjectAccess.ALLOWED
        items = [item for item in (current, proposed) if item is not None]
        if items and all(item.last.matches(actor) for item in items):
            return ObjectAccess.ALLOWED
        handed_back = (
            shift is not None
            and current is not None
            and proposed is not None
            and current.last.matches(actor)
            and _names(proposed.last, shift.person, workspace)
        )
        return ObjectAccess.ALLOWED if handed_back else ObjectAccess.DENIED

    def expires_at(item: RotationOverride) -> datetime:
        shift = shift_on(rotation, item.shift)
        end = shift.end if shift is not None else datetime.combine(item.shift, time(), tzinfo=UTC)
        return end + retention

    return ManagedKind(
        owner=OWNER,
        name=OVERRIDES_KIND,
        entity="rotation_override",
        model=RotationOverride,
        schema_version=1,
        permission=MANAGE_PERMISSION,
        retention=ExpiresAt(expires_at),
        set_check=set_check,
        object_check=object_check,
    )


def time_off_kind(rotations: tuple[Rotation, ...], *, clock: Clock, workspace: str | None) -> ManagedKind[TimeOff]:
    """The time-off kind: a member records their own; its expiry is the latest shift end holding the last day."""

    def placements(person: PersonKey) -> list[tuple[Rotation, OnCallPerson]]:
        return [
            (rotation, member) for rotation in rotations if (member := roster_member(rotation, person, workspace)) is not None
        ]

    async def set_check(items: Mapping[str, TimeOff], changed: str) -> str | None:
        item = items.get(changed)
        if item is None:
            return None
        placed = placements(item.member)
        if not placed:
            return RotationRefusal.MEMBER_ON_NO_ROTATION
        rotation, member = placed[0]
        if item.last_day < clock().astimezone(member_zone(rotation, member)).date():
            return RotationRefusal.TIME_OFF_ENDED
        return None

    async def object_check(
        actor: ActorReference, key: ItemKey, current: TimeOff | None, proposed: TimeOff | None
    ) -> ObjectAccess:
        items = [item for item in (current, proposed) if item is not None]
        return ObjectAccess.ALLOWED if items and all(item.member.matches(actor) for item in items) else ObjectAccess.DENIED

    def expires_at(item: TimeOff) -> datetime:
        ends = [
            shift_at(
                rotation,
                datetime.combine(item.last_day + timedelta(days=1), time(), tzinfo=member_zone(rotation, member))
                - timedelta(microseconds=1),
            ).end
            for rotation, member in placements(item.member)
        ]
        return max(ends, default=datetime.combine(item.last_day + timedelta(days=1), time(), tzinfo=UTC))

    return ManagedKind(
        owner=OWNER,
        name=TIME_OFF_KIND,
        entity="time_off",
        model=TimeOff,
        schema_version=1,
        permission=MANAGE_PERMISSION,
        retention=ExpiresAt(expires_at),
        set_check=set_check,
        object_check=object_check,
    )


class RotationAdmin:
    """The one write path for swaps and time off over the two kinds' writers; the API, Slack, the conflict check and the import call it.

    It also reads a rotation's overrides for the rotations source (``OverrideReader``).
    """

    def __init__(
        self,
        rotations: Mapping[str, Rotation],
        *,
        overrides: Mapping[str, ManagedWriter[RotationOverride]],
        time_off: ManagedWriter[TimeOff],
        clock: Clock,
        workspace: str | None,
        new_id: Callable[[], str] = lambda: uuid4().hex,
    ) -> None:
        self._rotations = rotations
        self._workspace = workspace
        self._overrides = overrides
        self._time_off = time_off
        self._clock = clock
        self._new_id = new_id

    async def swap(
        self,
        caller: AuditCaller,
        handle: str,
        shift: date,
        substitute: PersonKey,
        *,
        based_on: int | None,
        reason: str | None = None,
    ) -> OperationResult[ItemVersion[RotationOverride]]:
        """Put ``substitute`` on the shift starting on ``shift``; on the shift in progress, from now on.

        A future shift is swapped whole. On the shift in progress the handovers already made are
        kept and one from now on is appended, so who covered the worked part never changes, a swap
        back included. ``based_on`` is the version the caller saw (0 when there was no swap), so of
        two concurrent swaps one is written and the other is ``PRECONDITION_FAILED``; ``None`` names
        no version, and a write that loses its guard is recomputed, then ``WRITE_CONFLICT``.
        """
        rotation, writer = self._rotation(handle)
        if rotation is None or writer is None:
            return _no_rotation(handle)
        now = self._clock()
        key = ItemKey(handle, shift.isoformat())
        current = shift_on(rotation, shift)
        handovers: list[dict[str, Any]] = [{"to": substitute.model_dump()}]
        if current is not None and current.start <= now < current.end:
            latest = await writer.latest(key)
            if not latest.is_success:
                return OperationResult.error(latest.status, latest.message or "the swap could not be read", latest.error_code)
            made = latest.data.item if latest.data is not None else None
            worked = [handover for handover in made.handovers if handover.at is None or handover.at < now] if made else []
            handovers = [handover.model_dump(mode="json", exclude_none=True) for handover in worked]
            handovers.append({"at": now.isoformat(), "to": substitute.model_dump()})
        payload = {"shift": shift.isoformat(), "handovers": handovers}
        return await writer.write(caller, ItemKey(handle, shift.isoformat()), payload, based_on=based_on, reason=reason)

    async def cancel_swap(
        self, caller: AuditCaller, handle: str, shift: date, *, based_on: int | None, reason: str | None = None
    ) -> OperationResult[ItemVersion[RotationOverride]]:
        """Remove the swap of a shift that has not started."""
        _, writer = self._rotation(handle)
        if writer is None:
            return _no_rotation(handle)
        return await writer.delete(caller, ItemKey(handle, shift.isoformat()), based_on=based_on, reason=reason)

    async def list_swaps(self, handle: str) -> OperationResult[tuple[ItemVersion[RotationOverride], ...]]:
        """The live swaps of a rotation, by shift date."""
        _, writer = self._rotation(handle)
        if writer is None:
            return _no_rotation(handle)
        return await writer.list_scope(handle)

    async def overrides(self, handle: str) -> OperationResult[Mapping[date, Override]]:
        """The rotation's live overrides as domain values, keyed by shift date; an invalid item is skipped by the writer."""
        rotation, _ = self._rotation(handle)
        if rotation is None:
            return _no_rotation(handle)
        listed = await self.list_swaps(handle)
        if not listed.is_success:
            return OperationResult.error(listed.status, listed.message or "the swaps could not be read", listed.error_code)
        read: dict[date, Override] = {}
        for version in listed.data or ():
            if version.item is not None:
                read[version.item.shift] = to_override(rotation, version.item, self._workspace)
        return OperationResult.success(read)

    async def add_time_off(
        self, caller: AuditCaller, member: PersonKey, first_day: date, last_day: date, *, reason: str | None = None
    ) -> OperationResult[ItemVersion[TimeOff]]:
        """Declare ``member`` away from ``first_day`` to ``last_day`` included, under a new id."""
        payload = {"member": member.model_dump(), "first_day": first_day.isoformat(), "last_day": last_day.isoformat()}
        return await self._time_off.write(caller, ItemKey(TIME_OFF_SCOPE, self._new_id()), payload, based_on=0, reason=reason)

    async def remove_time_off(
        self, caller: AuditCaller, item_id: str, *, based_on: int | None, reason: str | None = None
    ) -> OperationResult[ItemVersion[TimeOff]]:
        """Remove one declared time off by its id."""
        return await self._time_off.delete(caller, ItemKey(TIME_OFF_SCOPE, item_id), based_on=based_on, reason=reason)

    async def list_time_off(self, member: PersonKey | None) -> OperationResult[tuple[ItemVersion[TimeOff], ...]]:
        """The live time off of ``member``, or of everyone when ``None``."""
        listed = await self._time_off.list_scope(TIME_OFF_SCOPE)
        if not listed.is_success or member is None:
            return listed
        mine = tuple(version for version in listed.data or () if version.item is not None and version.item.member == member)
        return OperationResult.success(mine)

    def rotation(self, handle: str) -> Rotation | None:
        """The loaded rotation under ``handle``, or ``None``."""
        return self._rotations.get(handle)

    def shift_holding(self, handle: str, day: date) -> Shift | None:
        """The computed shift holding local date ``day`` at the rotation's handover time, or ``None`` for no such rotation.

        Any day of a shift names it: the shift that starts on a Monday is named by that Monday or
        any later day before the next handover.
        """
        rotation = self._rotations.get(handle)
        if rotation is None:
            return None
        handover = rotation.start.timetz()
        return shift_at(rotation, datetime.combine(day, handover.replace(tzinfo=None), tzinfo=rotation.start.tzinfo))

    async def swap_of(self, handle: str, shift: date) -> OperationResult[ItemVersion[RotationOverride] | None]:
        """The live swap of the shift starting on ``shift``, or ``None`` when it has none."""
        _, writer = self._rotation(handle)
        if writer is None:
            return _no_rotation(handle)
        latest = await writer.latest(ItemKey(handle, shift.isoformat()))
        if not latest.is_success:
            return OperationResult.error(latest.status, latest.message or "the swap could not be read", latest.error_code)
        return OperationResult.success(latest.data)

    async def time_off_item(self, item_id: str) -> OperationResult[ItemVersion[TimeOff] | None]:
        """The live time off under ``item_id``, or ``None``."""
        return await self._time_off.latest(ItemKey(TIME_OFF_SCOPE, item_id))

    def _rotation(self, handle: str) -> tuple[Rotation | None, ManagedWriter[RotationOverride] | None]:
        return self._rotations.get(handle), self._overrides.get(handle)


def _no_rotation[T](handle: str) -> OperationResult[T]:
    return OperationResult.error(OperationStatus.NOT_FOUND, f"no rotation {handle!r}", ErrorCode.NOT_FOUND)
