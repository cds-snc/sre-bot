"""Providers of the on-call capability: the rotation files, the singleton lookup, and the scoped lookup and write service.

``get_oncall_service`` is the process-wide lookup over the rotation files and Opsgenie; it reads no
stored override. ``build_oncall_lookup`` and ``build_rotation_admin`` are built per invocation from
the entry point's service scope (decisions/dependency-injection.md): the lookup applies stored
overrides when [oncall] managed_overrides is on, and the admin is the one write path for swaps and
time off.
"""

from datetime import UTC, datetime
from functools import lru_cache

from capabilities.managed_content.api import build_managed_writer
from capabilities.oncall.adapters.opsgenie import OpsgenieSource
from capabilities.oncall.adapters.rotations import RotationsSource, load_rotation_schedules
from capabilities.oncall.domain import OPSGENIE, ROTATIONS, Schedule
from capabilities.oncall.schemas import SLACK_ISSUER_PREFIX
from capabilities.oncall.service import OnCallService
from capabilities.oncall.settings import OnCallSettings, get_oncall_settings
from capabilities.oncall.store import RotationAdmin, override_kind, time_off_kind
from contracts.services import ServiceResolver
from contracts.workplace import ConfiguredSystems, WorkplaceSystem


@lru_cache(maxsize=1)
def get_rotation_schedules() -> tuple[Schedule, ...]:
    """Load and validate the rotation files once; raises ValueError for an invalid or duplicated rotation."""
    return load_rotation_schedules()


@lru_cache(maxsize=1)
def get_oncall_service() -> OnCallService:
    """Build the service over the rotations source and the Opsgenie source."""
    return OnCallService({ROTATIONS: RotationsSource(get_rotation_schedules()), OPSGENIE: OpsgenieSource()})


def _now() -> datetime:
    return datetime.now(UTC)


def _slack_workspace(services: ServiceResolver) -> str | None:
    """``slack:<team id>`` of the configured Slack workspace, or None when Slack is not configured."""
    team = services.get(ConfiguredSystems).tenants().get(WorkplaceSystem.SLACK)
    return f"{SLACK_ISSUER_PREFIX}{team}" if team else None


def build_rotation_admin(services: ServiceResolver, settings: OnCallSettings | None = None) -> RotationAdmin:
    """The write service over one override writer per loaded rotation and the time-off writer, in this scope."""
    settings = settings or get_oncall_settings()
    workspace = _slack_workspace(services)
    rotations = {schedule.reference.id: schedule.rotations[0] for schedule in get_rotation_schedules()}
    overrides = {
        handle: build_managed_writer(
            override_kind(rotation, clock=_now, retention_days=settings.override_retention_days, workspace=workspace),
            services,
        )
        for handle, rotation in rotations.items()
    }
    time_off = build_managed_writer(time_off_kind(tuple(rotations.values()), clock=_now, workspace=workspace), services)
    return RotationAdmin(rotations, overrides=overrides, time_off=time_off, clock=_now, workspace=workspace)


def build_oncall_lookup(services: ServiceResolver, settings: OnCallSettings | None = None) -> OnCallService:
    """The lookup for this scope: stored overrides applied only when [oncall] managed_overrides is on."""
    settings = settings or get_oncall_settings()
    reader = build_rotation_admin(services, settings) if settings.managed_overrides else None
    return OnCallService({ROTATIONS: RotationsSource(get_rotation_schedules(), overrides=reader), OPSGENIE: OpsgenieSource()})
