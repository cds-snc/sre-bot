"""``RotationDesk``: the swap and time-off requests of the API and Slack, over ``RotationAdmin``.

Each request reads the item's live version and writes under it, so of two concurrent changes one is
written and the other is refused (decisions/managed-content.md). A caller who named a version (HTTP
``If-Match``) gets ``PRECONDITION_FAILED`` when it is not the live one; a caller who named none is
re-read once, then told ``WRITE_CONFLICT`` (decisions/errors-and-http.md, Conditional requests).
After a swap, the people it moves are told in a direct message (``SwapNotices``).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime

from capabilities.audit.api import AuditCaller
from capabilities.managed_content.api import ItemVersion
from capabilities.oncall.domain import SLACK_PLATFORM, Rotation, Shift, shift_on
from capabilities.oncall.schemas import PersonKey, RotationOverride, TimeOff
from capabilities.oncall.service.notices import SwapChange, SwapNotices
from capabilities.oncall.store import RotationAdmin, RotationRefusal
from contracts.operations import ErrorCode, OperationResult, OperationStatus

type Clock = Callable[[], datetime]

_MOVED = "the item changed since it was read; read it again"


@dataclass(frozen=True)
class VersionCondition:
    """The versions a caller accepts: any live one, or the ones named."""

    any: bool = False
    versions: frozenset[int] = field(default=frozenset())

    def holds(self, live: int | None) -> bool:
        """Whether the live version (``None``: nothing live) satisfies the condition."""
        if live is None:
            return False
        return self.any or live in self.versions


@dataclass(frozen=True)
class SwapDone:
    """A written swap or its removal, and the people a direct message could not reach."""

    version: ItemVersion[RotationOverride]
    missed: tuple[str, ...] = ()


class RotationDesk:
    """Swaps and time off as the surfaces ask for them."""

    def __init__(self, admin: RotationAdmin, *, notices: SwapNotices | None, workspace: str | None, clock: Clock) -> None:
        self._admin = admin
        self._notices = notices
        self._workspace = workspace
        self._clock = clock

    @property
    def admin(self) -> RotationAdmin:
        """The write service underneath, for reads."""
        return self._admin

    def person(self, user_id: str) -> PersonKey | None:
        """The stored key of a Slack user of the configured workspace; ``None`` without one."""
        return None if self._workspace is None else PersonKey(issuer=self._workspace, subject=user_id)

    async def swap(
        self,
        caller: AuditCaller,
        handle: str,
        shift: date,
        substitute: str,
        *,
        condition: VersionCondition | None = None,
        reason: str | None = None,
    ) -> OperationResult[SwapDone]:
        """Put ``substitute`` on the shift starting on ``shift``; from now on when the shift is in progress."""
        rotation = self._admin.rotation(handle)
        key = self.person(substitute)
        if rotation is None:
            return _no_rotation(handle)
        if key is None:
            return _no_workspace()
        for attempt in range(1 if condition is not None else 2):
            current = await self._admin.swap_of(handle, shift)
            if not current.is_success:
                return _relay(current)
            live = current.data
            if not _holds(condition, None if live is None else live.version):
                return _stale()
            written = await self._admin.swap(
                caller, handle, shift, key, based_on=0 if live is None else live.version, reason=reason
            )
            if _moved(written) and condition is None and attempt == 0:
                continue
            if not written.is_success or written.data is None:
                return _conflict_unless(condition, _relay(_expired_as(written, RotationRefusal.SHIFT_OVER)))
            before = live.item.last if live is not None and live.item is not None else self._scheduled(rotation, shift)
            return OperationResult.success(
                SwapDone(written.data, await self._notify(caller, handle, rotation, shift, before, key))
            )
        return _conflict()

    async def cancel(
        self,
        caller: AuditCaller,
        handle: str,
        shift: date,
        *,
        condition: VersionCondition | None = None,
        reason: str | None = None,
    ) -> OperationResult[SwapDone]:
        """Remove the swap of a shift that has not started; the shift goes back to its scheduled member."""
        rotation = self._admin.rotation(handle)
        if rotation is None:
            return _no_rotation(handle)
        for attempt in range(1 if condition is not None else 2):
            current = await self._admin.swap_of(handle, shift)
            if not current.is_success:
                return _relay(current)
            live = current.data
            if live is None:
                return OperationResult.error(OperationStatus.NOT_FOUND, "the shift has no swap", ErrorCode.NOT_FOUND)
            if not _holds(condition, live.version):
                return _stale()
            removed = await self._admin.cancel_swap(caller, handle, shift, based_on=live.version, reason=reason)
            if _moved(removed) and condition is None and attempt == 0:
                continue
            if not removed.is_success or removed.data is None:
                return _conflict_unless(condition, _relay(removed))
            scheduled = self._scheduled(rotation, shift)
            before = live.item.last if live.item is not None else None
            missed: tuple[str, ...] = ()
            if scheduled is not None:
                missed = await self._notify(caller, handle, rotation, shift, before, scheduled)
            return OperationResult.success(SwapDone(removed.data, missed))
        return _conflict()

    async def add_time_off(
        self, caller: AuditCaller, member: str, first_day: date, last_day: date, *, reason: str | None = None
    ) -> OperationResult[ItemVersion[TimeOff]]:
        """Declare ``member`` away from ``first_day`` to ``last_day`` included."""
        key = self.person(member)
        if key is None:
            return _no_workspace()
        added = await self._admin.add_time_off(caller, key, first_day, last_day, reason=reason)
        return _expired_as(added, RotationRefusal.TIME_OFF_ENDED)

    async def remove_time_off(
        self, caller: AuditCaller, item_id: str, *, condition: VersionCondition | None = None, reason: str | None = None
    ) -> OperationResult[ItemVersion[TimeOff]]:
        """Remove one declared time off by its id."""
        for attempt in range(1 if condition is not None else 2):
            current = await self._admin.time_off_item(item_id)
            if not current.is_success:
                return _relay(current)
            live = current.data
            if live is None:
                return OperationResult.error(OperationStatus.NOT_FOUND, "no such time off", ErrorCode.NOT_FOUND)
            if not _holds(condition, live.version):
                return _stale()
            removed = await self._admin.remove_time_off(caller, item_id, based_on=live.version, reason=reason)
            if _moved(removed) and condition is None and attempt == 0:
                continue
            return removed if removed.is_success else _conflict_unless(condition, removed)
        return _conflict()

    async def list_time_off(self, member: str | None) -> OperationResult[tuple[ItemVersion[TimeOff], ...]]:
        """The live time off of ``member`` (a Slack user id), or of everyone when ``None``."""
        if member is None:
            return await self._admin.list_time_off(None)
        key = self.person(member)
        if key is None:
            return _no_workspace()
        return await self._admin.list_time_off(key)

    def _scheduled(self, rotation: Rotation, shift: date) -> PersonKey | None:
        computed = shift_on(rotation, shift)
        account = None if computed is None else computed.person.account
        if account is None or account.platform != SLACK_PLATFORM:
            return None
        return self.person(account.account_id)

    async def _notify(
        self, caller: AuditCaller, handle: str, rotation: Rotation, day: date, before: PersonKey | None, after: PersonKey
    ) -> tuple[str, ...]:
        shift: Shift | None = shift_on(rotation, day)
        if self._notices is None or shift is None:
            return ()
        now = self._clock()
        change = SwapChange(handle, rotation, shift, before, after, from_now=shift.start <= now < shift.end)
        return await self._notices.swapped(change, caller.actor)


def _holds(condition: VersionCondition | None, live: int | None) -> bool:
    return condition is None or condition.holds(live)


def _stale[T]() -> OperationResult[T]:
    return OperationResult.error(OperationStatus.PERMANENT_ERROR, _MOVED, ErrorCode.PRECONDITION_FAILED)


def _expired_as[T](result: OperationResult[T], refusal: RotationRefusal) -> OperationResult[T]:
    """The writer refuses an item whose expiry has passed before the kind's checks run: say it as the kind's refusal."""
    if result.error_code != ErrorCode.INVALID_STATE or RotationRefusal.of(result.message) is not None:
        return result
    return OperationResult.error(OperationStatus.PERMANENT_ERROR, refusal, ErrorCode.INVALID_STATE)


def _moved[T](result: OperationResult[T]) -> bool:
    return result.error_code == ErrorCode.PRECONDITION_FAILED


def _conflict_unless[T](condition: VersionCondition | None, result: OperationResult[T]) -> OperationResult[T]:
    """A guard the caller never named that was lost is a conflict, not a failed precondition."""
    return _conflict() if condition is None and _moved(result) else result


def _conflict[T]() -> OperationResult[T]:
    return OperationResult.error(OperationStatus.PERMANENT_ERROR, _MOVED, ErrorCode.WRITE_CONFLICT)


def _relay[T, U](result: OperationResult[U]) -> OperationResult[T]:
    return OperationResult.error(result.status, result.message or "the item could not be read", result.error_code)


def _no_rotation[T](handle: str) -> OperationResult[T]:
    return OperationResult.error(OperationStatus.NOT_FOUND, f"no rotation {handle!r}", ErrorCode.NOT_FOUND)


def _no_workspace[T]() -> OperationResult[T]:
    return OperationResult.error(
        OperationStatus.PERMANENT_ERROR, "no Slack workspace is configured", ErrorCode.CONFIG_NOT_CONFIGURED
    )
