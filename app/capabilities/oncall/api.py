"""Public surface of the on-call capability: the lookup, its domain types and the provider.

Features import this module only (decisions/plugin-architecture.md). ``OnCallLookup`` answers who
is on call for a schedule; the reference's ``system`` selects the source, never a setting. Every
lookup returns an ``OperationResult``: an unknown system is ``PERMANENT_ERROR``
``ADAPTER_NOT_FOUND``, and a source that fails returns its classified status, so the consumer
decides what a missing answer means for it. Unexpected exceptions propagate.
"""

from datetime import datetime
from typing import Protocol

from capabilities.oncall.domain import (
    MANAGE_PERMISSION,
    OPSGENIE,
    ROTATIONS,
    SCHEDULE_SYSTEMS,
    Account,
    OnCallPerson,
    Override,
    Rotation,
    Schedule,
    SchedulePurpose,
    ScheduleReference,
    Shift,
)
from capabilities.oncall.schemas import PersonKey, RotationOverride, TimeOff
from capabilities.oncall.service.desk import RotationDesk, SwapDone, VersionCondition
from capabilities.oncall.store import RotationAdmin, RotationRefusal
from contracts.operations.result import OperationResult
from contracts.services import ServiceResolver

__all__ = [
    "MANAGE_PERMISSION",
    "OPSGENIE",
    "ROTATIONS",
    "SCHEDULE_SYSTEMS",
    "Account",
    "OnCallLookup",
    "OnCallPerson",
    "Override",
    "PersonKey",
    "Rotation",
    "RotationAdmin",
    "RotationDesk",
    "RotationRefusal",
    "RotationOverride",
    "Schedule",
    "SchedulePurpose",
    "ScheduleReference",
    "Shift",
    "SwapDone",
    "TimeOff",
    "VersionCondition",
    "build_oncall_lookup",
    "build_rotation_admin",
    "build_rotation_desk",
    "configured_rotations",
    "get_oncall_lookup",
]


class OnCallLookup(Protocol):
    """Who is on call, and the schedules, across every schedule source."""

    async def on_call_now(
        self, reference: ScheduleReference, *, rotation: str | None = None
    ) -> OperationResult[tuple[OnCallPerson, ...]]:
        """Return who is covered now for the schedule, optionally for one named rotation.

        Covered now: empty outside coverage hours or with nobody assigned (a coverage gap), not a failure.
        """
        ...

    async def get_schedule(self, reference: ScheduleReference, *, horizon_weeks: int = 12) -> OperationResult[Schedule]:
        """Return the schedule with the active shift and those starting within ``horizon_weeks``."""
        ...

    async def schedule_purpose(self, reference: ScheduleReference) -> OperationResult[SchedulePurpose]:
        """Return what the schedule is for, as its source holds it; Opsgenie schedules are ``on_call``.

        A consumer that invites people acts only on a successful ``ON_CALL``: any other answer,
        or a failure, means nobody from this schedule (decisions/oncall.md).
        """
        ...

    async def coverage_resumes(self, reference: ScheduleReference) -> OperationResult[datetime | None]:
        """Return when the schedule's coverage starts again, during a gap in its coverage hours.

        ``None`` while someone is covered, for a schedule without coverage hours, and from Opsgenie
        (its own restrictions already shape ``on_call_now``; no request is made).
        """
        ...

    async def list_schedules(self, system: str) -> OperationResult[tuple[ScheduleReference, ...]]:
        """Return the schedules the system's source itself knows (none for a source keyed by consumer references)."""
        ...


def get_oncall_lookup() -> OnCallLookup:
    """Return the singleton lookup over the self-managed rotations and Opsgenie.

    Opsgenie settings are read at each call, so an unconfigured tenant is a result, not a boot failure.
    """
    from capabilities.oncall.providers import get_oncall_service  # noqa: PLC0415 - providers import the service, which imports this module

    return get_oncall_service()


def configured_rotations() -> tuple[ScheduleReference, ...]:
    """Return the references of the self-managed rotations loaded from the rotation files.

    Synchronous and offline: it reads the loaded files only, so config-time code (job registration)
    can call it inside the running event loop.
    """
    from capabilities.oncall.providers import get_rotation_schedules  # noqa: PLC0415 - providers import the service, which imports this module

    return tuple(schedule.reference for schedule in get_rotation_schedules())


def build_oncall_lookup(services: ServiceResolver) -> OnCallLookup:
    """Return the lookup for an entry point's service scope: stored swaps apply when [oncall] managed_overrides is on."""
    from capabilities.oncall.providers import build_oncall_lookup as build  # noqa: PLC0415 - providers import the service, which imports this module

    return build(services)


def build_rotation_admin(services: ServiceResolver) -> RotationAdmin:
    """Return the write service for swaps and time off in an entry point's service scope."""
    from capabilities.oncall.providers import build_rotation_admin as build  # noqa: PLC0415 - providers import the service, which imports this module

    return build(services)


def build_rotation_desk(services: ServiceResolver) -> RotationDesk:
    """Return the surfaces' swap and time-off requests in an entry point's service scope."""
    from capabilities.oncall.providers import build_rotation_desk as build  # noqa: PLC0415 - providers import the service, which imports this module

    return build(services)
