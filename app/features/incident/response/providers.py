"""Feature-local dependency wiring for the incident response subdomain.

Resolves the core ports the response services write through, so the entry
points name one place to substitute them (decisions/testing.md, provider
substitution) and never import adapters.
"""

from datetime import timedelta

from capabilities.ai_writing.api import AIWriter, get_ai_writer
from capabilities.audit.api import AuditTrail, build_audit_trail
from capabilities.oncall.api import OnCallLookup, get_oncall_lookup
from capabilities.people.api import People, build_people
from contracts.coordination import ConditionalWriteStore
from contracts.languages import LanguagePolicy
from contracts.records import RecordStore
from contracts.services import ServiceResolver
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.common.vocabulary import IncidentRole, Severity
from features.incident.core.api import (
    IncidentConversation,
    IncidentListProjection,
    IncidentListRebuild,
    IncidentReport,
    IncidentStore,
    IncidentTranscriptReader,
    LegacyRolesReader,
    PlacementScheduleLookup,
    VideoCall,
    build_incident_store,
    build_timeline_store,
    get_incident_conversation,
    get_incident_list_projection,
    get_incident_list_rebuild,
    get_incident_report,
    get_incident_transcript_reader,
    get_legacy_roles_reader,
    get_placement_schedule_lookup,
    get_video_call,
)
from features.incident.response.adapters.alert_acknowledgements import RecordStoreAlertAcknowledgements
from features.incident.response.adapters.claims import ThreadedClaims
from features.incident.response.adapters.sentinel import SentinelArchiveEventSink, SentinelResponseEventSink
from features.incident.response.interfaces import AlertAcknowledgements, ArchiveEventSink, Claims, ResponseEventSink
from features.incident.response.service.capture import CapturePorts
from features.incident.response.service.card import CardProjector, CardRenderer
from features.incident.response.service.declare import ChatSurface, DeclarePolicy, DeclarePorts
from features.incident.response.service.list_rebuild import ListRebuildPorts
from features.incident.response.service.members import MemberPolicy
from features.incident.response.service.nudge import NudgePorts
from features.incident.response.service.summary import SummaryPolicy
from features.incident.response.settings import SecurityIncidentConversation, get_incident_response_settings


def incident_report() -> IncidentReport:
    """Return the process-wide ``IncidentReport``."""
    return get_incident_report()


def incident_list_projection() -> IncidentListProjection:
    """Return the process-wide ``IncidentListProjection``."""
    return get_incident_list_projection()


def incident_list_rebuild() -> IncidentListRebuild:
    """Return the process-wide ``IncidentListRebuild``."""
    return get_incident_list_rebuild()


def incident_conversation() -> IncidentConversation:
    """Return the process-wide ``IncidentConversation``."""
    return get_incident_conversation()


def incident_transcript_reader() -> IncidentTranscriptReader:
    """Return the process-wide ``IncidentTranscriptReader``."""
    return get_incident_transcript_reader()


def video_call() -> VideoCall:
    """Return the process-wide ``VideoCall``, whose ``link`` renders the incident's call in show."""
    return get_video_call()


def legacy_roles_reader() -> LegacyRolesReader:
    """Return the process-wide ``LegacyRolesReader`` (TODO(TASK-145.13): deleted with the legacy roles bridge)."""
    return get_legacy_roles_reader()


def archive_event_sink() -> ArchiveEventSink:
    """Return the sink the archived event is sent to (TODO(TASK-122): the audit capability's sink)."""
    return SentinelArchiveEventSink()


def placement_schedule_lookup() -> PlacementScheduleLookup:
    """Return the placement schedule lookup (TODO(TASK-165.1): the product catalogue answers it)."""
    return get_placement_schedule_lookup()


def offered_severities() -> tuple[Severity, ...]:
    """Return the severity levels offered for a new choice, in display order, read now."""
    return get_incident_core_settings().offered_severities


def people(services: ServiceResolver) -> People:
    """Return the people capability over the scope's records contract."""
    return build_people(services)


def audit_trail(services: ServiceResolver) -> AuditTrail:
    """Return the audit trail over the scope's records contract."""
    return build_audit_trail(services)


def member_policy(slack_tenant: str | None) -> MemberPolicy:
    """Return the [incident_response] member settings, read now, with the Slack tenant accounts are named in."""
    settings = get_incident_response_settings()
    return MemberPolicy(
        enabled=settings.members_enabled,
        slack_tenant=slack_tenant,
        change_roles=settings.member_change_roles,
        max_added=settings.members_max_added,
    )


def security_flag_change_roles() -> tuple[IncidentRole, ...]:
    """Return the incident roles whose holders may turn the security flag off, read now."""
    return get_incident_response_settings().security_flag_change_roles


def security_incidents_are_private() -> bool:
    """Say whether an incident declared as a security incident gets a private conversation, read now."""
    return get_incident_response_settings().security_incident_conversation is SecurityIncidentConversation.PRIVATE


def oncall_lookup() -> OnCallLookup:
    """Return the on-call capability's lookup."""
    return get_oncall_lookup()


def ai_writer() -> AIWriter:
    """Return the AI writing capability's process writer."""
    return get_ai_writer()


def summary_policy() -> SummaryPolicy:
    """Return the summary's history bounds, zone, completion budget and AI rule, read now."""
    settings = get_incident_response_settings()
    return SummaryPolicy(
        history_limit=settings.summary_history_limit,
        max_history_limit=settings.summary_max_history_limit,
        default_since=timedelta(hours=settings.summary_default_since_hours),
        time_zone=get_incident_core_settings().time_zone,
        max_output_tokens=settings.summary_max_output_tokens,
        security_incident_ai=get_incident_core_settings().security_incident_ai,
    )


def claims(store: ConditionalWriteStore) -> Claims:
    """Return claims over the scope's conditional-write store, failing closed."""
    return ThreadedClaims(store)


def capture_ports(records: RecordStore, claims_store: ConditionalWriteStore, systems: ConfiguredSystems) -> CapturePorts:
    """Return the ports one timeline capture or removal runs through, built over the scope's stores."""
    settings = get_incident_core_settings()
    return CapturePorts(
        incidents=build_incident_store(records, systems, settings),
        timeline=build_timeline_store(records, settings),
        reports=incident_report(),
        transcripts=incident_transcript_reader(),
        claims=claims(claims_store),
    )


def nudge_ports(records: RecordStore, claims_store: ConditionalWriteStore, systems: ConfiguredSystems) -> NudgePorts:
    """Return the ports one stale nudge run goes through, built over the scope's stores."""
    return NudgePorts(
        incidents=build_incident_store(records, systems, get_incident_core_settings()),
        conversations=incident_conversation(),
        transcripts=incident_transcript_reader(),
        claims=claims(claims_store),
        events=response_event_sink(),
    )


def list_rebuild_ports(records: RecordStore, systems: ConfiguredSystems) -> ListRebuildPorts:
    """Return the ports one incident list rebuild run goes through, built over the scope's records."""
    return ListRebuildPorts(
        incidents=build_incident_store(records, systems, get_incident_core_settings()), sheet=incident_list_rebuild()
    )


def declare_policy() -> DeclarePolicy:
    """Return the declare policy from the ``[incident_response]`` slice and ``[incident_core]``'s naming keys, read now."""
    core = get_incident_core_settings()
    return DeclarePolicy.from_settings(
        get_incident_response_settings(),
        production=not core.dev_conversation_names,
        conversation_name_attempts=core.conversation_name_attempts,
    )


def alert_acknowledgements(records: RecordStore) -> AlertAcknowledgements:
    """Return the alert acknowledgement counter over the scope's record store (TODO(TASK-37.6.2): the webhooks port)."""
    return RecordStoreAlertAcknowledgements(records)


def response_event_sink() -> ResponseEventSink:
    """Return the sink the declare's and the stale notice's events are sent to (TODO(TASK-122): the audit capability's sink)."""
    return SentinelResponseEventSink()


def card_projector(
    incidents: IncidentStore,
    conversations: IncidentConversation,
    claims_port: Claims,
    languages: LanguagePolicy,
    renderer: CardRenderer,
) -> CardProjector:
    """Return the projector that posts and refreshes incident cards over the scope's stores (decisions/incident-management.md)."""
    settings = get_incident_response_settings()
    return CardProjector(
        incidents=incidents,
        conversations=conversations,
        claims=claims_port,
        renderer=renderer,
        languages=languages,
        lookup_messages=settings.card_lookup_messages,
        refresh_attempts=settings.card_refresh_attempts,
    )


def declare_ports(
    records: RecordStore,
    claims_store: ConditionalWriteStore,
    systems: ConfiguredSystems,
    languages: LanguagePolicy,
    *,
    card_renderer: CardRenderer,
) -> DeclarePorts:
    """Return the ports one declare runs through, built over the scope's stores.

    No chat surface without a Slack tenant; with one, the surface carries the card
    projector over the same conversation port, rendering with the caller's ``card_renderer``.
    """
    incidents = build_incident_store(records, systems, get_incident_core_settings())
    claims_port = claims(claims_store)
    slack_tenant = systems.tenants().get(WorkplaceSystem.SLACK)
    chat = None
    if slack_tenant is not None:
        conversations = incident_conversation()
        cards = card_projector(incidents, conversations, claims_port, languages, card_renderer)
        chat = ChatSurface(conversations, tenant=slack_tenant, languages=languages, cards=cards)
    return DeclarePorts(
        incidents=incidents,
        reports=incident_report(),
        video_calls=video_call(),
        projection=incident_list_projection(),
        claims=claims_port,
        schedules=placement_schedule_lookup(),
        oncall=oncall_lookup(),
        chat=chat,
    )
