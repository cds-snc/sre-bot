"""Public surface of the incident core package.

Subdomains of the incident feature import this module and nothing else from
``core``: the interfaces every subdomain works on, their domain types, the
functions that build or provide their implementations, and
``find_incident_for_conversation``, the command check every incident command
applies first, and ``check_incident_role``, the check before a change the record limits
to some incident roles. ``check_security_confirmation`` is the check every subdomain applies before
incident content reaches a model, and ``render_transcript`` the one rendering of a
transcript for it. ``IncidentStore`` reads the incident record and
``StatusUpdateStore`` and ``TimelineStore`` keep each public status update and each
timeline entry as its own record under the incident id; entry points build them per
service scope with ``build_incident_store``, ``build_status_update_store`` and
``build_timeline_store`` and pass them, with the conversation reference they build, to
the subdomain services. ``captured_entry_id`` derives a captured message's entry id.
``build_legacy_upgrade`` builds the incident legacy upgrade (``LegacyUpgrade``,
reporting an ``UpgradeReport``) from the services its job resolves per run.
``IncidentReport`` works on the incident report the record references
(``ReportReference``), its timeline of captured messages included;
``get_incident_report`` provides the Google Docs one.
``IncidentConversation`` writes to the incident's conversation
(``ConversationReference``); ``get_incident_conversation`` provides the Slack one,
and ``conversation_is_writable`` is the check every caller applies before a write.
``IncidentTranscriptReader`` reads what was said in a conversation, one message for
capture (``CapturedMessage``) and whether a person posted; ``slack_message_posted_at``
is the posted time of a Slack message id.
``VideoCall`` creates the incident's video call (``VideoCallReference``);
``get_video_call`` provides the Google Meet one.
``MeetingScheduler`` books, reads, changes and deletes meetings on one calendar
(``MeetingRequest``, ``MeetingChange``, ``ScheduledMeeting``);
``build_meeting_scheduler`` builds the Google Calendar one for a calendar id.
``CalendarAvailability`` reads people's free/busy (``AttendeeBusy``, ``BusyInterval``);
``get_calendar_availability`` provides the Google Calendar one.
``IncidentListProjection`` writes the incident list sheet (append a row, update the status
cell); ``get_incident_list_projection`` provides the Google Sheets one.
``IncidentListRebuild`` rewrites the whole sheet from incidents in place (``ListRebuildPlan``);
``get_incident_list_rebuild`` provides the Google Sheets one. ``IncidentStore.read_all`` is the
whole-table read a batch job rebuilds from (``IncidentScan``), and ``IncidentStore.list_open_page`` the
read a listing pages on (``OpenIncidentPage``).
``can_view`` is the one policy on who may see an incident (``IncidentViewer``), and ``no_such_incident``
the refusal a hidden incident and an unknown one share.
``read_incident_roles`` reads an incident's roles from the record, else through ``LegacyRolesReader``
(the legacy read bridge, deleted by TASK-145.13).
``resolve_new_incident_system`` resolves the new-incident policy against the
configured systems; the declare path's plugin calls it at startup.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Protocol, runtime_checkable

import structlog

from capabilities.oncall.api import ScheduleReference
from contracts.configuration import SettingError
from contracts.languages import MultilingualText
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.records import RecordStore
from contracts.workplace import ConfiguredSystems, TenantVerifier, WorkplaceSystem
from features.incident.common.settings import IncidentCoreSettings, SecurityIncidentAI
from features.incident.common.vocabulary import IncidentRole, IncidentStatus, StatusUpdateStage
from features.incident.core.adapters.google_calendar import GoogleCalendarAvailability, GoogleCalendarMeetingScheduler
from features.incident.core.adapters.google_docs import GoogleDocsIncidentReport
from features.incident.core.adapters.google_meet import GoogleMeetVideoCall
from features.incident.core.adapters.google_sheets import GoogleSheetsIncidentListProjection
from features.incident.core.adapters.i18n import translate
from features.incident.core.adapters.legacy_roles import GoogleDriveLegacyRolesReader
from features.incident.core.adapters.legacy_schedule import GoogleDrivePlacementScheduleLookup
from features.incident.core.adapters.list_rows import ListRebuildPlan
from features.incident.core.adapters.slack import (
    build_incident_conversation,
    build_incident_transcript_reader,
    slack_conversation_link,
    slack_message_posted_at,
)
from features.incident.core.adapters.timeline_items import captured_entry_id
from features.incident.core.domain import (
    AttendeeBusy,
    BindingKind,
    BulletBlock,
    BusyInterval,
    CapturedMessage,
    ConversationName,
    ConversationReference,
    DocumentField,
    DocumentSection,
    DraftBlock,
    DraftSectionBody,
    DraftWriteResult,
    ExternalCaseReference,
    HeadingBlock,
    Incident,
    IncidentBinding,
    IncidentChanges,
    IncidentMember,
    IncidentViewer,
    Keep,
    MeetingAttachment,
    MeetingBooking,
    MeetingChange,
    MeetingRequest,
    MeetingStatus,
    MemberSource,
    MessageReference,
    MessageTag,
    ParagraphBlock,
    PostmortemMeetingReference,
    ReferenceKind,
    ReportPlacement,
    ReportReference,
    ReportTemplateProfile,
    ResourceReference,
    ScheduledMeeting,
    SectionDraft,
    SeverityChange,
    StatusUpdate,
    StatusUpdateOrigin,
    StatusUpdateState,
    StatusUpdateText,
    TextRun,
    TimelineEntry,
    TimelineEntryKind,
    TranscriptMessage,
    VideoCallReference,
    can_view,
    format_incident_time,
    incident_conversation_names,
    is_restricted,
    render_transcript,
)
from features.incident.core.legacy_upgrade import LegacyUpgrade, RolesRead, UpgradeReport
from features.incident.core.store import (
    IncidentScan,
    IncidentStore,
    MemberStore,
    OpenIncident,
    OpenIncidentPage,
    RecordIncidentStore,
    RecordMemberStore,
    RecordStatusUpdateStore,
    RecordTimelineStore,
    StatusUpdateStore,
    TimelineStore,
    bindings_table,
    incidents_table,
    members_table,
    no_such_incident,
    status_updates_table,
    timeline_table,
)

logger = structlog.get_logger()

__all__ = [
    "IncidentMember",
    "MemberSource",
    "MemberStore",
    "build_member_store",
    "AttendeeBusy",
    "BindingKind",
    "BulletBlock",
    "BusyInterval",
    "CalendarAvailability",
    "CapturedMessage",
    "ConversationName",
    "ConversationReference",
    "DocumentField",
    "DocumentSection",
    "DraftBlock",
    "DraftSectionBody",
    "DraftWriteResult",
    "ExternalCaseReference",
    "HeadingBlock",
    "Incident",
    "IncidentBinding",
    "IncidentChanges",
    "IncidentConversation",
    "IncidentListProjection",
    "IncidentListRebuild",
    "IncidentScan",
    "IncidentReport",
    "IncidentStore",
    "IncidentTranscriptReader",
    "IncidentViewer",
    "Keep",
    "LegacyRolesReader",
    "LegacyUpgrade",
    "ListRebuildPlan",
    "MeetingAttachment",
    "MeetingBooking",
    "MeetingChange",
    "MeetingRequest",
    "MeetingScheduler",
    "MeetingStatus",
    "MessageReference",
    "MessageTag",
    "OpenIncident",
    "OpenIncidentPage",
    "ParagraphBlock",
    "PlacementScheduleLookup",
    "PostmortemMeetingReference",
    "ReferenceKind",
    "ReportPlacement",
    "ReportReference",
    "ReportTemplateProfile",
    "ResourceReference",
    "ScheduledMeeting",
    "SectionDraft",
    "SecurityCheck",
    "SeverityChange",
    "StatusUpdate",
    "StatusUpdateOrigin",
    "StatusUpdateStage",
    "StatusUpdateState",
    "StatusUpdateStore",
    "StatusUpdateText",
    "TextRun",
    "TimelineEntry",
    "TimelineEntryKind",
    "TimelineStore",
    "TranscriptMessage",
    "UpgradeReport",
    "VideoCall",
    "VideoCallReference",
    "build_incident_store",
    "build_legacy_upgrade",
    "build_meeting_scheduler",
    "build_status_update_store",
    "build_timeline_store",
    "can_view",
    "captured_entry_id",
    "check_incident_role",
    "check_security_confirmation",
    "conversation_is_writable",
    "find_incident_for_conversation",
    "format_incident_time",
    "get_calendar_availability",
    "get_incident_conversation",
    "get_incident_list_projection",
    "get_incident_list_rebuild",
    "get_incident_report",
    "get_incident_transcript_reader",
    "get_legacy_roles_reader",
    "get_placement_schedule_lookup",
    "get_video_call",
    "incident_conversation_names",
    "is_restricted",
    "no_such_incident",
    "read_incident_roles",
    "render_transcript",
    "resolve_new_incident_system",
    "slack_conversation_link",
    "slack_message_posted_at",
    "translate",
]


@runtime_checkable
class IncidentTranscriptReader(Protocol):
    """Interface reading what was said in an incident's conversation, named by its ``ConversationReference``.

    Name resolution, ordering, time conversion and filtering happen behind the
    interface. A reference of a system the implementation does not serve is a
    PERMANENT_ERROR with ``UNSUPPORTED_OPERATION``; platform failures are
    classified results, and an error the platform's table does not name raises.
    The methods are awaited; an adapter over a blocking client offloads inside.
    """

    async def conversation_started_at(self, conversation: ConversationReference) -> OperationResult[datetime | None]:
        """Return when the conversation started, timezone-aware UTC.

        The data is ``None`` when the conversation carries no creation time; on a
        non-success the caller applies its own fallback window.
        """
        ...

    async def read_transcript(
        self,
        conversation: ConversationReference,
        *,
        since: datetime,
        limit: int,
        exclude_own_and_system_messages: bool = False,
    ) -> OperationResult[Sequence[TranscriptMessage]]:
        """Return the conversation's messages posted since ``since``, oldest first.

        Thread replies are included, interleaved by time, each message once.

        Args:
            conversation: The conversation to read.
            since: Timezone-aware start of the window.
            limit: Maximum number of messages in the transcript, replies
                included; the newest are kept.
            exclude_own_and_system_messages: Drop this bot's own posts and the
                platform's system events (joins, topic changes and the like).

        Returns:
            The messages in chronological order, or the classified failure of
            the first read; a failure after it keeps what was read.
        """
        ...

    async def read_message(self, conversation: ConversationReference, message_id: str) -> OperationResult[CapturedMessage]:
        """Return the one message ``message_id`` names, as the timeline shows it, with its link.

        A thread reply is read itself, never its parent. A message that cannot be
        read is NOT_FOUND; a failed name or link lookup fails the read. An answer
        without a link is a PERMANENT_ERROR with ``INVALID_RESPONSE``.
        """
        ...

    async def read_permalink(self, conversation: ConversationReference, message_id: str) -> OperationResult[str]:
        """Return the message's link without reading the message.

        An answer without a link is a PERMANENT_ERROR with ``INVALID_RESPONSE``.
        """
        ...

    async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
        """Say whether a person, not a bot or the platform, posted since ``since`` (timezone-aware).

        Every page is read until a person is found; a failed page is the classified
        result, never ``False``. A reply counts only when it was also sent to the conversation.
        """
        ...


@runtime_checkable
class IncidentConversation(Protocol):
    """Interface writing to an incident's conversation, named by its ``ConversationReference``.

    Callers check ``conversation_is_writable`` before a write. Who the calls run
    as and how the vendor is reached stay behind the interface. A reference of a
    system the implementation does not serve is a PERMANENT_ERROR with
    ``UNSUPPORTED_OPERATION``; a conversation the bot cannot write to (archived,
    not a member, read-only) refuses writes with ``CONVERSATION_NOT_WRITABLE``;
    other platform failures are classified results, and an error the platform's
    table does not name raises. Writes are not replayed after a failure that
    may have been applied.

    ``create`` makes one attempt under the name it is given, rendered under the
    platform's own naming rules, and reports a taken name as an expected
    outcome; ``find_own`` finds the bot's own conversation of a name. Choosing
    the next name, and deciding that an existing
    conversation is the incident's own, belong to the caller
    (decisions/incident-management.md, one conversation per incident).
    """

    async def create(self, name: ConversationName, *, private: bool) -> OperationResult[ConversationReference]:
        """Create a conversation named after ``name``, the bot its first member, private when ``private``.

        A name already in use (by any conversation, archived ones included) is a
        PERMANENT_ERROR with ``CONVERSATION_NAME_TAKEN``, logged at info only: the
        caller tries its next name. Platform refusals to create are
        ``CONVERSATION_NOT_WRITABLE``; no configured tenant is
        ``CONFIG_NOT_CONFIGURED``. The call is never replayed.
        """
        ...

    async def find_own(self, name: ConversationName, *, private: bool = False) -> OperationResult[ConversationReference | None]:
        """Return the bot's own open conversation named exactly as ``name`` renders, or ``None``.

        With ``private`` only a private one is returned, so a caller that asked for a
        private conversation never takes a public one over.

        Run after a create that did not succeed, before trying another name: the
        platform may have created the conversation before the failure.
        """
        ...

    async def post(
        self,
        conversation: ConversationReference,
        text: str | MultilingualText,
        *,
        blocks: Sequence[Mapping[str, object]] = (),
        thread: MessageReference | None = None,
        tag: MessageTag | None = None,
    ) -> OperationResult[MessageReference]:
        """Post ``text`` as the bot and return the posted message's reference.

        A ``MultilingualText`` is laid out by the platform (decisions/languages.md);
        a plain string is accepted until TASK-145.13. ``blocks`` lays the message
        out; ``text`` stays its notification fallback. ``thread`` posts it as a reply
        to that message; ``tag`` marks it so ``find_own_message`` finds it again.

        Raises:
            ValueError: ``thread`` is a message in another conversation.
        """
        ...

    async def update(
        self,
        message: MessageReference,
        text: str | MultilingualText,
        *,
        blocks: Sequence[Mapping[str, object]] = (),
    ) -> OperationResult[MessageReference]:
        """Replace the bot's own ``message`` with ``text`` and ``blocks`` in place, keeping its tag.

        A message the conversation no longer holds (deleted) is NOT_FOUND; a
        conversation archived or frozen since is ``CONVERSATION_NOT_WRITABLE``; an
        edit the platform refuses is a PERMANENT_ERROR carrying the platform's code.
        """
        ...

    async def pin(self, message: MessageReference) -> OperationResult[None]:
        """Pin ``message`` in its conversation; one already pinned counts as pinned.

        A missing permission is UNAUTHORIZED, a platform limit a PERMANENT_ERROR
        carrying the platform's code, and a platform without pins
        ``UNSUPPORTED_OPERATION``: callers log a failed pin and go on.
        """
        ...

    async def find_own_message(
        self, conversation: ConversationReference, tag: MessageTag, *, max_messages: int
    ) -> OperationResult[MessageReference | None]:
        """Return the newest message the bot posted with ``tag``, reading at most ``max_messages`` newest messages; ``None`` if none.

        Run after a post that did not succeed, before posting again: the platform
        may have posted the message before the failure.

        Raises:
            ValueError: ``max_messages`` is below 1.
        """
        ...

    async def set_topic(self, conversation: ConversationReference, text: str) -> OperationResult[None]:
        """Set the conversation's topic to ``text``."""
        ...

    async def create_canvas(self, conversation: ConversationReference, markdown: str) -> OperationResult[None]:
        """Give the conversation its canvas, written from ``markdown``; a conversation that has one counts as done."""
        ...

    async def group_members(self, conversation: ConversationReference, group_id: str) -> OperationResult[tuple[str, ...]]:
        """Return the account ids in the user group ``group_id``, in the conversation's system and tenant.

        The ids are ready for ``invite``; an unknown group is NOT_FOUND.
        """
        ...

    async def account_ids_for(
        self, conversation: ConversationReference, emails: Sequence[str]
    ) -> OperationResult[tuple[str, ...]]:
        """Return the account ids of ``emails`` in the conversation's system and tenant, in order.

        The ids are ready for ``invite``. An email with no account is skipped and
        logged at info; no emails is an empty tuple without a call. Resolving an
        email to an account is tolerated until the people capability links
        accounts (decisions/people-and-accounts.md, TASK-83.6).
        """
        ...

    async def members(self, conversation: ConversationReference) -> OperationResult[tuple[str, ...]]:
        """Return the account ids of the conversation's people, in the platform's order.

        Only human, active accounts: bots, app users and deactivated accounts are left
        out by the platform's own flags, never by a name. An unknown conversation is
        NOT_FOUND.
        """
        ...

    async def account_emails(
        self, conversation: ConversationReference, account_ids: Sequence[str]
    ) -> OperationResult[Mapping[str, str | None]]:
        """Return each asked account's email in the conversation's system and tenant.

        An account with no email, or unknown to the platform, maps to ``None``: the caller
        skips and names it. No accounts is an empty mapping without a call. An email is a
        lookup attribute, never a key (decisions/people-and-accounts.md); reading it from
        the platform is tolerated until the people capability links accounts.
        """
        ...

    async def set_purpose(self, conversation: ConversationReference, text: str) -> OperationResult[None]:
        """Set the conversation's purpose (its description) to ``text``."""
        ...

    async def purpose(self, conversation: ConversationReference) -> OperationResult[str]:
        """Return the conversation's purpose text; an empty string when it has none."""
        ...

    async def add_bookmark(self, conversation: ConversationReference, title: str, link: str) -> OperationResult[None]:
        """Add a link titled ``title`` to the conversation's bookmarks."""
        ...

    async def invite(self, conversation: ConversationReference, account_ids: Sequence[str]) -> OperationResult[None]:
        """Invite chat accounts, ids in the conversation's system and tenant.

        Accounts already in the conversation count as invited; no accounts is a
        success without a call.
        """
        ...

    async def remove(self, conversation: ConversationReference, account_id: str) -> OperationResult[None]:
        """Remove one chat account from the conversation; an account not in it, or the bot itself, counts as removed."""
        ...

    async def archive(self, conversation: ConversationReference) -> OperationResult[None]:
        """Archive the conversation; one already archived is a success."""
        ...

    async def join(self, conversation: ConversationReference) -> OperationResult[None]:
        """Make the bot a member of the conversation; already a member is a success.

        A step of a write that needs membership (archive), never part of the
        writability check. An archived conversation, or one the bot cannot join
        (a private channel it left), is refused as ``CONVERSATION_NOT_WRITABLE``.
        """
        ...

    async def is_writable(self, conversation: ConversationReference) -> OperationResult[bool]:
        """Say whether the bot can write to the conversation (not archived, a member), without changing it."""
        ...

    async def is_private(self, conversation: ConversationReference) -> OperationResult[bool]:
        """Say whether only the conversation's members can find and read it."""
        ...


@runtime_checkable
class IncidentReport(Protocol):
    """Interface working on an incident's report document, named by the record's ``ReportReference``.

    Who the calls run as and how the vendor is reached stay behind the interface;
    no method takes a delegation subject or credentials. A reference of a system
    the implementation does not serve is a PERMANENT_ERROR with
    ``UNSUPPORTED_OPERATION``. Platform failures are classified results, never
    exceptions. Every method but the pure ``link`` is awaited; an adapter over a
    blocking SDK offloads inside its own methods, never its callers.
    """

    async def list_placements(self) -> OperationResult[tuple[ReportPlacement, ...]]:
        """Return the places a new report can be filed in, sorted by label.

        For Google, the subfolders of [incident_core] ``folder_id`` other than the
        templates folder, read live. An empty ``folder_id`` is
        ``CONFIG_NOT_CONFIGURED``; a failed read is a classified result.
        """
        ...

    async def create_from_template(
        self, title: str, placement: ReportPlacement | None = None
    ) -> OperationResult[ReportReference]:
        """Create a new report titled ``title`` from the configured template, filed in ``placement``.

        No placement files it in the configured folder. Returns the new report's
        reference, link included. An empty [incident_core] ``folder_id`` or
        ``report_template_id``, or no tenant to name the reference with, is a
        PERMANENT_ERROR with ``CONFIG_NOT_CONFIGURED`` whose message names the key;
        a placement of another system is ``UNSUPPORTED_OPERATION``.
        """
        ...

    async def replace_placeholders(self, report: ReportReference, values: Mapping[str, str]) -> OperationResult[None]:
        """Replace every occurrence of each key in the report with its value (case-sensitive).

        Success whether or not a key occurred; a report that cannot be found is NOT_FOUND.
        """
        ...

    async def set_status_text(self, report: ReportReference, status: IncidentStatus) -> OperationResult[None]:
        """Rewrite the report's status line to show ``status``.

        An implementation over a blocking SDK offloads inside the method.
        Success whether or not a line occurred; a report that cannot be found
        is NOT_FOUND.
        """
        ...

    async def read_sections(
        self, report: ReportReference, profile: ReportTemplateProfile
    ) -> OperationResult[Sequence[DocumentSection]]:
        """Return the report's heading-delimited sections in document order; the report is only read.

        The profile's labels name the template's labelled values, which are not sections.
        """
        ...

    async def write_draft_copy(
        self,
        report: ReportReference,
        bodies: Sequence[DraftSectionBody],
        fields: Sequence[DocumentField],
        profile: ReportTemplateProfile,
    ) -> OperationResult[DraftWriteResult]:
        """Write a new copy of the report filled in with the section bodies and fields.

        The blocks are written as they are given and the profile says how the template's
        own labelled lines, guidance and title are treated. Each call creates a new copy
        beside the report; the report itself is never written to. Nothing to write (no
        bodies and no fields) is a failure.
        """
        ...

    async def append_timeline_entry(self, report: ReportReference, entry: TimelineEntry) -> OperationResult[None]:
        """Add a captured message to the report's timeline, in chronological order, once per message.

        The report identifies an entry by its message link (for Slack, the channel and
        the full ts of the permalink), so only a ``MESSAGE`` entry whose
        ``source_message`` holds a url can be held; any other entry (a manual note, a
        system kind, no link) is a PERMANENT_ERROR with ``UNSUPPORTED_OPERATION`` naming
        the cause. A message already in the timeline is a success with no write.
        Concurrent edits are absorbed by one bounded optimistic-concurrency recompute
        ([incident_core] ``timeline_update_attempts`` guarded writes, each from a fresh
        read, no sleep), never a retry. A missing report is NOT_FOUND, a refused one
        UNAUTHORIZED, a read or write that timed out ``TIMEOUT``, an unusable answer
        TRANSIENT_ERROR ``DOCUMENT_UNREADABLE`` and a report without the timeline markers
        ``RANGE_NOT_FOUND``; other failures are classified results.
        """
        ...

    async def remove_timeline_entry(self, report: ReportReference, message: MessageReference) -> OperationResult[None]:
        """Remove every timeline entry of ``message`` from the report.

        The message needs its url, as for ``append_timeline_entry``; without one it is
        ``UNSUPPORTED_OPERATION``. A message not in the timeline is a success. Failures
        follow ``append_timeline_entry``.
        """
        ...

    def link(self, report: ReportReference) -> str | None:
        """Return the report's stored link, unformatted; ``None`` when the reference holds none."""
        ...


def build_incident_store(records: RecordStore, systems: ConfiguredSystems, settings: IncidentCoreSettings) -> IncidentStore:
    """Return the ``IncidentStore`` over the resolved ``RecordStore``.

    A plain function, called by an entry point inside its service scope with the
    services it resolved there. The table names come from the incident core
    settings (incidents, bindings and timeline); the tenants the legacy item bridge needs are copied from the
    configured-systems read, so a system not configured has no tenant. The
    new-incident policy is not read: only the declare path resolves it, so
    reading existing incidents never depends on it.
    """
    return RecordIncidentStore(
        records,
        incidents_table(settings.incidents_table),
        dict(systems.tenants()),
        bindings=bindings_table(settings.bindings_table),
        timeline=timeline_table(settings.timeline_table),
    )


def build_member_store(records: RecordStore, settings: IncidentCoreSettings) -> MemberStore:
    """Return the ``MemberStore`` over the resolved ``RecordStore``, in the configured members table."""
    return RecordMemberStore(records, members_table(settings.members_table))


def build_status_update_store(records: RecordStore, settings: IncidentCoreSettings) -> StatusUpdateStore:
    """Return the ``StatusUpdateStore`` over the resolved ``RecordStore``.

    A plain function, called by an entry point inside its service scope with the
    records contract it resolved there. The table name comes from the incident
    core settings.
    """
    return RecordStatusUpdateStore(records, status_updates_table(settings.status_updates_table))


def build_timeline_store(records: RecordStore, settings: IncidentCoreSettings) -> TimelineStore:
    """Return the ``TimelineStore`` over the resolved ``RecordStore``.

    A plain function, called by an entry point inside its service scope with the
    records contract it resolved there. The table name comes from the incident
    core settings.
    """
    return RecordTimelineStore(records, timeline_table(settings.timeline_table))


def build_legacy_upgrade(
    records: RecordStore,
    systems: ConfiguredSystems,
    verifier: TenantVerifier,
    settings: IncidentCoreSettings,
    *,
    read_roles: RolesRead,
) -> LegacyUpgrade:
    """Return the incident legacy upgrade over the resolved ``RecordStore``.

    A plain function, called by the upgrade job inside its service scope with the
    services it resolved there. The incidents and bindings table names and the
    whole-table read cap come from the incident core settings; the tenants are copied from the
    configured-systems read, as for the read path's bridge, and the verifier
    confirms the Slack one before any write. ``read_roles`` reads a report's
    legacy roles synchronously; the job edge runs ``LegacyRolesReader.read`` on
    its run's event loop (TODO(TASK-145.13): delete with the roles step).
    """
    return LegacyUpgrade(
        records,
        incidents_table(settings.incidents_table),
        dict(systems.tenants()),
        verifier,
        settings.full_read_max_items,
        bindings=bindings_table(settings.bindings_table),
        read_roles=read_roles,
    )


@lru_cache(maxsize=1)
def get_incident_report() -> IncidentReport:
    """Return the process-wide Google-Docs-backed ``IncidentReport``."""
    return GoogleDocsIncidentReport()


@runtime_checkable
class VideoCall(Protocol):
    """Interface creating an incident's video call, named by the record's ``VideoCallReference``.

    Who the calls run as and how the vendor is reached stay behind the interface;
    no method takes a delegation subject or credentials. ``create`` is async: an
    implementation over a blocking SDK offloads inside its own methods, callers
    never do (decisions/outbound-clients.md). Platform failures are classified
    results, never exceptions.
    """

    async def create(self) -> OperationResult[VideoCallReference]:
        """Create a new video call and return its reference, link included.

        One attempt: the vendor offers no idempotency key, so a failed create is
        not retried behind the caller. No tenant to name the reference with is a
        PERMANENT_ERROR with ``CONFIG_NOT_CONFIGURED`` whose message names the key.
        """
        ...

    def link(self, call: VideoCallReference) -> str | None:
        """Return the stored link of the call; a reference of a system the implementation does not serve has none."""
        ...


@lru_cache(maxsize=1)
def get_video_call() -> VideoCall:
    """Return the process-wide Google-Meet-backed ``VideoCall``."""
    return GoogleMeetVideoCall()


@runtime_checkable
class MeetingScheduler(Protocol):
    """Interface booking and keeping meetings on one calendar; the calendar owns each meeting's time.

    Purpose-neutral: it knows nothing of postmortems, and the caller holds the meeting
    policy (title, duration, time zone, who is invited). Meetings are named by the
    vendor's id, which the caller stores in its own reference. Every method is async:
    an implementation over a blocking SDK offloads inside its own methods
    (decisions/outbound-clients.md). Platform failures are classified results, never
    exceptions; a deleted or cancelled meeting is NOT_FOUND with ``ErrorCode.NOT_FOUND``.
    """

    def meeting_id(self, idempotency_key: str) -> str:
        """Return the id of the meeting booked under the key, whether it is booked, deleted or never was; no call is made.

        A caller chaining its keys names the next one after a deleted meeting, which ``create`` cannot return.
        """
        ...

    async def create(self, request: MeetingRequest) -> OperationResult[MeetingBooking]:
        """Book the meeting, inviting the attendees, and return it.

        Idempotent on ``request.idempotency_key``: a repeat with the key returns the meeting
        it booked, marked ``replayed``. The key of a meeting deleted since is a
        PERMANENT_ERROR with ``ErrorCode.NOT_FOUND``: a new booking needs a new key, and the
        caller moves on to its next one. Invitees cannot change the meeting or invite others.
        """
        ...

    async def get(self, meeting_id: str) -> OperationResult[ScheduledMeeting]:
        """Return the meeting as the calendar holds it now.

        A meeting without a start and end time (an all-day hand edit) is a PERMANENT_ERROR
        with ``ErrorCode.INVALID_RESPONSE``.
        """
        ...

    async def patch(
        self, meeting_id: str, change: MeetingChange, *, if_version: str | None = None
    ) -> OperationResult[ScheduledMeeting]:
        """Change the fields the change sets, notify the invitees and return the meeting; one attempt.

        With ``if_version`` (a ``ScheduledMeeting.version`` read before), the change applies
        only while the meeting is still at that version; a meeting changed since is a
        PERMANENT_ERROR with ``ErrorCode.WRITE_CONFLICT`` and nothing is changed.
        """
        ...

    async def delete(self, meeting_id: str, *, if_version: str | None = None) -> OperationResult[None]:
        """Delete the meeting and notify the invitees; deleting a meeting already deleted succeeds.

        With ``if_version``, as for ``patch``: one attempt, and a meeting changed since is a
        PERMANENT_ERROR with ``ErrorCode.WRITE_CONFLICT`` and stays.
        """
        ...


def build_meeting_scheduler(calendar_id: str) -> MeetingScheduler:
    """Return the Google-Calendar-backed ``MeetingScheduler`` for ``calendar_id`` (the caller's setting).

    Raises:
        ValueError: ``calendar_id`` is blank.
    """
    return GoogleCalendarMeetingScheduler(calendar_id)


@runtime_checkable
class CalendarAvailability(Protocol):
    """Interface reading when people are busy; it never books or changes anything.

    It holds no availability policy (working hours, holidays, quorum): the caller does.
    Async, offloading inside its own methods; platform failures are classified results.
    """

    async def busy_periods(
        self, emails: Sequence[str], start: datetime, end: datetime
    ) -> OperationResult[Mapping[str, AttendeeBusy]]:
        """Return one answer per requested address, keyed by its stripped, case-folded spelling.

        A person whose calendar could not be read is ``busy=None`` (unknown), never an empty
        tuple (free). A failed read is an error result, never everyone free.

        Raises:
            ValueError: ``start`` or ``end`` is naive, or ``end`` is not after ``start``.
        """
        ...


@lru_cache(maxsize=1)
def get_calendar_availability() -> CalendarAvailability:
    """Return the process-wide Google-Calendar-backed ``CalendarAvailability``."""
    return GoogleCalendarAvailability()


@runtime_checkable
class IncidentListProjection(Protocol):
    """Write-only view of the incident list sheet, one row per incident keyed by its id; never read back as a source of truth.

    Every method upserts on ``incident.id``, so a retried or repeated write
    converges and a missing row is written in full. A change writes only its own
    cells on a keyed row (a status D, times F to J), so writes of different
    changes never overwrite each other; two writes of the same kind that land
    out of order leave the older values until the next such write or the
    scheduled rebuild (decisions/workplace-systems.md, rule 5). An incident
    without a report, conversation or product is written with blank or plain
    cells, never refused. The methods are async: an implementation over a
    blocking SDK offloads inside its own methods (decisions/outbound-clients.md).
    Platform failures are classified results, never exceptions.
    """

    async def append_row(self, incident: Incident) -> OperationResult[None]:
        """Write the incident's full row: in place when it has one, otherwise appended.

        No sheet id or Google tenant configured is a PERMANENT_ERROR with
        ``CONFIG_NOT_CONFIGURED``; a conversation of another chat system is a
        PERMANENT_ERROR with ``UNSUPPORTED_OPERATION``.
        """
        ...

    async def update_status(self, incident: Incident, status: IncidentStatus) -> OperationResult[None]:
        """Set the Status cell of the incident's row; with no row, write the full row carrying ``status``."""
        ...

    async def update_times(self, incident: Incident) -> OperationResult[None]:
        """Set the time cells (F to J) of the incident's row from ``incident``; with no keyed row, write the full row."""
        ...


@runtime_checkable
class IncidentListRebuild(Protocol):
    """Rebuild of the incident list sheet from incidents the caller read; the sheet is written, never a source of truth.

    ``rebuild`` locates each incident's row by its key, plans the sheet and, with
    ``apply``, writes the plan unless it is blocked (rows to append while rows
    stay unmatched); rows keep their positions and a failed apply leaves the
    sheet as it was. Rows keyed by one of ``kept_ids`` are left untouched and not
    counted as unmatched. It is async: an implementation over a blocking SDK
    offloads inside its own method. Platform failures are classified results,
    never exceptions; no sheet id or Google tenant is a PERMANENT_ERROR with
    ``CONFIG_NOT_CONFIGURED``, a conversation on another chat system one with
    ``UNSUPPORTED_OPERATION``.
    """

    async def rebuild(
        self, incidents: Sequence[Incident], *, apply: bool, kept_ids: Collection[str] = ()
    ) -> OperationResult[ListRebuildPlan]:
        """Return the plan, written when ``apply`` and not blocked."""
        ...


@lru_cache(maxsize=1)
def get_incident_list_projection() -> IncidentListProjection:
    """Return the process-wide Google-Sheets-backed ``IncidentListProjection``."""
    return GoogleSheetsIncidentListProjection()


@lru_cache(maxsize=1)
def get_incident_list_rebuild() -> IncidentListRebuild:
    """Return the process-wide Google-Sheets-backed ``IncidentListRebuild``."""
    return GoogleSheetsIncidentListProjection()


@lru_cache(maxsize=1)
def get_incident_conversation() -> IncidentConversation:
    """Return the process-wide Slack-backed ``IncidentConversation``."""
    return build_incident_conversation()


@lru_cache(maxsize=1)
def get_incident_transcript_reader() -> IncidentTranscriptReader:
    """Return the process-wide Slack-backed ``IncidentTranscriptReader``."""
    return build_incident_transcript_reader()


@runtime_checkable
class LegacyRolesReader(Protocol):
    """Interface reading the roles the legacy ``roles manage`` kept on an incident's report.

    Legacy only: the report's Drive properties ``ic_id`` and ``ol_id`` hold the incident commander and the
    operations lead of an incident whose record holds no role yet. It reads and never writes.

    TODO(TASK-145.13): delete with ``read_incident_roles`` once the legacy upgrade job's backfill reports
    nothing pending.
    """

    async def read(self, report: ReportReference) -> OperationResult[Mapping[IncidentRole, str]]:
        """Return the roles the report carries (a role it does not carry is absent).

        A report of a system the implementation does not serve is a PERMANENT_ERROR with
        ``UNSUPPORTED_OPERATION``; a missing report is NOT_FOUND.
        """
        ...


@lru_cache(maxsize=1)
def get_legacy_roles_reader() -> LegacyRolesReader:
    """Return the process-wide Google-Drive-backed ``LegacyRolesReader`` (TODO(TASK-145.13): delete)."""
    return GoogleDriveLegacyRolesReader()


@runtime_checkable
class PlacementScheduleLookup(Protocol):
    """Interface answering the on-call schedule of a report placement, for the declare's on-call invite.

    Interim: the product catalogue answers a product's ``ScheduleReference`` once TASK-165.1
    builds it; until then the chosen placement's folder holds it (tolerated, owner TASK-165.1).

    TODO(TASK-165.1): delete once the catalogue answers it.
    """

    async def schedule_for(self, placement: ReportPlacement) -> OperationResult[ScheduleReference | None]:
        """Return the placement's schedule, ``None`` when it has none.

        A placement of a system the implementation does not serve is a PERMANENT_ERROR with
        ``UNSUPPORTED_OPERATION``; a failed read is the classified result.
        """
        ...


@lru_cache(maxsize=1)
def get_placement_schedule_lookup() -> PlacementScheduleLookup:
    """Return the process-wide Google-Drive-backed ``PlacementScheduleLookup`` (TODO(TASK-165.1): delete)."""
    return GoogleDrivePlacementScheduleLookup()


async def read_incident_roles(incident: Incident, legacy: LegacyRolesReader) -> Mapping[IncidentRole, str | None]:
    """Return the incident's five roles: the record's when any is set, else the legacy report's commander and lead.

    An incident whose record holds no role and whose report is a Google document reads the report's Drive
    properties through ``legacy``; the other three roles are then unset. A failed read is logged and yields the
    record's (empty) roles, so a role that cannot be read shows as unassigned.

    TODO(TASK-145.13): drop the legacy read with ``LegacyRolesReader``.
    """
    recorded: dict[IncidentRole, str | None] = {role: getattr(incident, role.value) for role in IncidentRole}
    if any(recorded.values()) or incident.report is None or incident.report.system is not WorkplaceSystem.GOOGLE:
        return recorded
    read = await legacy.read(incident.report)
    if not read.is_success or read.data is None:
        logger.warning(
            "incident_legacy_roles_read_failed",
            incident_id=incident.id,
            operation_status=read.status.value,
            error_code=read.error_code,
        )
        return recorded
    return {role: read.data.get(role) for role in IncidentRole}


NEW_INCIDENT_SYSTEM_SETTING = "incident_core.new_incident_system"


def resolve_new_incident_system(policy: WorkplaceSystem | None, systems: ConfiguredSystems) -> WorkplaceSystem:
    """Return the system that creates a new incident's report and video call (decisions/incident-management.md).

    A set policy resolves to that system when it is configured; an unset policy
    resolves to the only configured system. No implicit choice is made among
    several configured systems.

    Raises:
        SettingError: The named system is not configured, no system is configured,
            or the policy is unset while several are; it names the policy's setting.
    """
    configured = list(systems.tenants())
    if policy is not None:
        if policy in configured:
            return policy
        raise SettingError(NEW_INCIDENT_SYSTEM_SETTING, f"names {policy.value}, which is not configured")
    if len(configured) == 1:
        return configured[0]
    if not configured:
        raise SettingError(NEW_INCIDENT_SYSTEM_SETTING, "no workplace system is configured")
    names = ", ".join(sorted(system.value for system in configured))
    raise SettingError(NEW_INCIDENT_SYSTEM_SETTING, f"is unset while several systems are configured ({names}); name one")


async def find_incident_for_conversation(store: IncidentStore, conversation: ConversationReference) -> OperationResult[Incident]:
    """Resolve the command's conversation to its incident, or a classified refusal.

    The command check every incident command applies first. A conversation that
    belongs to no incident is NOT_FOUND with ``NOT_AN_INCIDENT``; one that maps
    to several is PERMANENT_ERROR with ``AMBIGUOUS_INCIDENT_CONVERSATION``; a
    store failure is a classified error result, never an exception.
    """
    return await store.find_by_conversation(conversation)


def check_incident_role(
    incident: Incident, user_id: str, roles: Collection[IncidentRole]
) -> OperationResult[IncidentRole | None]:
    """Say whether a person may make a change the record limits to some incident roles.

    The record alone decides (decisions/incident-management.md, who may change what). A
    holder of one of ``roles`` is allowed, and the result names the role, the first in
    ``IncidentRole`` order when they hold several. When nobody holds any of ``roles``, the
    person who declared the incident is allowed and the result carries no role. Anyone
    else is refused as PERMANENT_ERROR with ``INCIDENT_ROLE_REQUIRED``, logged once as
    ``incident_role_refused``; the caller answers the person privately.

    Args:
        incident: The incident record, whose roles and declarer are read.
        user_id: Platform user id of the person asking.
        roles: The roles that may make the change; at least one.

    Raises:
        ValueError: ``roles`` is empty.
    """
    if not roles:
        raise ValueError("check_incident_role needs at least one allowed role in roles")
    allowed = [role for role in IncidentRole if role in roles]
    holders = {role: getattr(incident, role.value) for role in allowed}
    for role in allowed:
        if holders[role] == user_id:
            return OperationResult.success(role)
    if user_id == incident.declared_by and not any(holders.values()):
        return OperationResult.success(None)
    logger.info("incident_role_refused", incident_id=incident.id, user_id=user_id, roles=[role.value for role in allowed])
    return OperationResult.permanent_error(
        "only an allowed incident role, or the declarer when none is held, may make this change",
        ErrorCode.INCIDENT_ROLE_REQUIRED,
    )


@dataclass(frozen=True)
class SecurityCheck:
    """Whether incident content may reach a model; the caller words and logs a refusal, the check logs a confirmation.

    Attributes:
        allowed: The responder confirmed, or the incident is not a security incident.
        failed_read: The flag's failed read, when that is why the check refused.
        switched_off: The organisation's rule refused, so no confirmation may be offered.
    """

    allowed: bool
    failed_read: OperationResult[bool] | None = None
    switched_off: bool = False


async def check_security_confirmation(
    incidents: IncidentStore,
    incident_id: str,
    *,
    confirmed: bool,
    user_id: str,
    action: str,
    security_incident_ai: SecurityIncidentAI,
) -> SecurityCheck:
    """Say whether the incident's content may reach a model without (or with) the responder's confirmation.

    Confirmation is explicit consent, so the flag is not read when given. Otherwise
    only a flag read as false allows: a security incident is refused, and so is a
    flag that cannot be read (decisions/incident-management.md, the security guard).
    Under the ``off`` rule a confirmation changes nothing: the flag is read, and a
    refusal is ``switched_off``. Each confirmed call is logged once, ``incident_security_confirmed``, with the incident,
    who confirmed and for what, and never incident content.

    Args:
        incidents: Reads the security flag.
        incident_id: The incident whose content would be sent.
        confirmed: The responder confirmed this one request.
        user_id: Platform user id of the responder asking.
        action: What the content is sent for, for example ``summarize``.
        security_incident_ai: The organisation's rule, ``[incident_core] security_incident_ai``.
    """
    switched_off = security_incident_ai is SecurityIncidentAI.OFF
    if confirmed and not switched_off:
        logger.info("incident_security_confirmed", incident_id=incident_id, user_id=user_id, action=action)
        return SecurityCheck(allowed=True)
    flag = await incidents.read_security_flag(incident_id)
    if not flag.is_success:
        return SecurityCheck(allowed=False, failed_read=flag, switched_off=switched_off)
    if flag.data is False:
        return SecurityCheck(allowed=True)
    return SecurityCheck(allowed=False, switched_off=switched_off)


async def conversation_is_writable(
    conversations: IncidentConversation, conversation: ConversationReference | None
) -> OperationResult[bool]:
    """Say whether the bot can write to the incident's conversation; the check before every write.

    ``None`` (an incident without a conversation) is not writable and makes no
    call. A failed check is the classified result, for the caller to skip the
    write or report it.
    """
    if conversation is None:
        return OperationResult.success(False)
    return await conversations.is_writable(conversation)
