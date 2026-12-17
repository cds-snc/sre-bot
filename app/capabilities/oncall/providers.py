"""Providers of the on-call capability: the rotation files, the singleton lookup, and the scoped lookup and write service.

``get_oncall_service`` is the process-wide lookup over the rotation files and Opsgenie; it reads no
stored override. ``build_oncall_lookup`` and ``build_rotation_admin`` are built per invocation from
the entry point's service scope (decisions/dependency-injection.md): the lookup applies stored
overrides when [oncall] managed_overrides is on, and the admin is the one write path for swaps and
time off.
"""

from datetime import UTC, datetime, timedelta
from functools import lru_cache

from capabilities.managed_content.api import build_managed_writer
from capabilities.oncall.adapters.claims import StorePostClaims
from capabilities.oncall.adapters.opsgenie import OpsgenieSource
from capabilities.oncall.adapters.rotations import RotationFile, RotationsSource, handover_posts, load_rotation_files
from capabilities.oncall.adapters.slack import SlackConversationPoster
from capabilities.oncall.domain import OPSGENIE, ROTATIONS, HandoverPost, Schedule
from capabilities.oncall.schemas import SLACK_ISSUER_PREFIX
from capabilities.oncall.service.announcements import HandoverAnnouncer, HandoverPolicy, PostWording
from capabilities.oncall.service.desk import RotationDesk
from capabilities.oncall.service.lookup import OnCallService
from capabilities.oncall.service.notices import SwapNotices
from capabilities.oncall.settings import OnCallSettings, get_oncall_settings
from capabilities.oncall.store import RotationAdmin, override_kind, time_off_kind
from contracts.coordination import ConditionalWriteStore
from contracts.i18n.translator import Translator
from contracts.languages import LanguagePolicy
from contracts.services import ServiceResolver
from contracts.workplace import ConfiguredSystems, WorkplaceSystem


@lru_cache(maxsize=1)
def get_rotation_files() -> tuple[RotationFile, ...]:
    """Load and validate the rotation files once; raises ValueError for an invalid or duplicated rotation."""
    return load_rotation_files()


@lru_cache(maxsize=1)
def get_rotation_schedules() -> tuple[Schedule, ...]:
    """The loaded rotation files as schedules."""
    return tuple(file.to_schedule() for file in get_rotation_files())


def get_handover_posts() -> dict[str, HandoverPost]:
    """The handover post of each loaded rotation that has one, by handle."""
    return handover_posts(get_rotation_files())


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


def build_handover_announcer(services: ServiceResolver, settings: OnCallSettings | None = None) -> HandoverAnnouncer:
    """The handover post for one job run: the scoped lookup (stored swaps when on), Slack, and the claims store."""
    settings = settings or get_oncall_settings()
    team = services.get(ConfiguredSystems).tenants().get(WorkplaceSystem.SLACK)
    policy = services.get(LanguagePolicy)

    def languages(channel_id: str) -> tuple[str, ...]:
        if team is None:
            return policy.reply_languages(None)
        return policy.shared_languages(system=WorkplaceSystem.SLACK, tenant=team, conversation_id=channel_id)

    return HandoverAnnouncer(
        get_handover_posts(),
        lookup=build_oncall_lookup(services, settings),
        poster=SlackConversationPoster(),
        claims=StorePostClaims(services.get(ConditionalWriteStore)),
        wording=PostWording(services.get(Translator), languages),
        policy=HandoverPolicy(
            grace=timedelta(minutes=settings.handover_post_grace_minutes),
            failure_channel=settings.failure_notice_channel or None,
            failure_group=settings.failure_notice_group or None,
        ),
        clock=_now,
    )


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


def build_rotation_desk(services: ServiceResolver, settings: OnCallSettings | None = None) -> RotationDesk:
    """The surfaces' swap and time-off requests in this scope; swaps are told by direct message when Slack is configured."""
    workspace = _slack_workspace(services)
    notices = None
    if workspace is not None:
        policy = services.get(LanguagePolicy)
        notices = SwapNotices(SlackConversationPoster(), services.get(Translator), policy.reply_languages)
    return RotationDesk(build_rotation_admin(services, settings), notices=notices, workspace=workspace, clock=_now)


def build_oncall_lookup(services: ServiceResolver, settings: OnCallSettings | None = None) -> OnCallService:
    """The lookup for this scope: stored overrides applied only when [oncall] managed_overrides is on."""
    settings = settings or get_oncall_settings()
    reader = build_rotation_admin(services, settings) if settings.managed_overrides else None
    return OnCallService({ROTATIONS: RotationsSource(get_rotation_schedules(), overrides=reader), OPSGENIE: OpsgenieSource()})
