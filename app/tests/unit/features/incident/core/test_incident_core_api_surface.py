"""Unit tests for the public surface of the incident core package."""

import dataclasses
import inspect
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from slack_sdk.web.async_client import AsyncWebClient

import features.incident.core as core
from contracts.operations.result import OperationResult
from contracts.plugins.namespace import PLUGIN_NAMESPACE
from features.incident.common import vocabulary
from features.incident.common.vocabulary import IncidentRole, IncidentStatus
from features.incident.core import api
from features.incident.core.adapters import google_docs
from features.incident.core.adapters import slack as slack_adapter
from features.incident.core.adapters.in_memory import (
    InMemoryIncidentReport,
    InMemoryIncidentStore,
    InMemoryStatusUpdateStore,
)
from features.incident.core.domain import ResourceReference
from features.incident.core.store import RecordIncidentStore, RecordStatusUpdateStore
from tests.factories.incident import incident_on, slack_conversation

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clear_provider_cache() -> Iterator[None]:
    """Keep the cached reader and conversation from leaking between tests."""
    api.get_incident_transcript_reader.cache_clear()
    api.get_incident_conversation.cache_clear()
    yield
    api.get_incident_transcript_reader.cache_clear()
    api.get_incident_conversation.cache_clear()


def test_api_exports_exactly_the_public_names() -> None:
    """Subdomains reach core through these names only; a new export is a deliberate change."""
    assert sorted(api.__all__) == [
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
        "IncidentMember",
        "IncidentReport",
        "IncidentScan",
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
        "MemberSource",
        "MemberStore",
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
        "build_member_store",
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
    assert all(hasattr(api, name) for name in api.__all__)


def test_status_update_stage_is_the_common_vocabulary_type() -> None:
    """The stage is defined once, in common/; core re-exports that same class."""
    assert api.StatusUpdateStage is vocabulary.StatusUpdateStage


def test_transcript_message_is_frozen_with_an_optional_time() -> None:
    """The message is an immutable value: author and text, and a time only when the platform gave one."""
    message = api.TranscriptMessage(author="Alice", text="hi")

    assert message.posted_at is None
    assert api.TranscriptMessage(author="Alice", text="hi", posted_at=datetime(2026, 1, 1, tzinfo=UTC)).posted_at is not None
    with pytest.raises(dataclasses.FrozenInstanceError):
        message.text = "edited"  # type: ignore[misc]


def test_interface_signatures_carry_only_plain_and_domain_types() -> None:
    """No platform payload, SDK type or platform time format crosses the interface."""
    started = inspect.signature(api.IncidentTranscriptReader.conversation_started_at)
    read = inspect.signature(api.IncidentTranscriptReader.read_transcript)

    assert {name: p.annotation for name, p in started.parameters.items() if name != "self"} == {
        "conversation": api.ConversationReference
    }
    assert started.return_annotation == OperationResult[datetime | None]
    assert {name: p.annotation for name, p in read.parameters.items() if name != "self"} == {
        "conversation": api.ConversationReference,
        "since": datetime,
        "limit": int,
        "exclude_own_and_system_messages": bool,
    }
    assert read.parameters["exclude_own_and_system_messages"].default is False
    assert read.return_annotation == OperationResult[Sequence[api.TranscriptMessage]]


_REPORT_METHODS = (
    "list_placements",
    "create_from_template",
    "replace_placeholders",
    "read_sections",
    "write_draft_copy",
    "append_timeline_entry",
    "remove_timeline_entry",
)
_READER_METHODS = ("conversation_started_at", "read_transcript", "read_message", "read_permalink", "people_posted_since")


@pytest.mark.parametrize(
    ("owner", "names"),
    [
        (api.IncidentReport, _REPORT_METHODS),
        (google_docs.GoogleDocsIncidentReport, _REPORT_METHODS),
        (InMemoryIncidentReport, _REPORT_METHODS),
        (api.IncidentTranscriptReader, _READER_METHODS),
        (slack_adapter.SlackIncidentTranscriptReader, _READER_METHODS),
    ],
)
def test_report_and_transcript_reader_methods_are_awaited(owner: type, names: tuple[str, ...]) -> None:
    """Async callers await the report and the reader; only the report's pure link stays a plain call."""
    for name in names:
        assert inspect.iscoroutinefunction(getattr(owner, name)), name
    if hasattr(owner, "link"):
        assert not inspect.iscoroutinefunction(owner.link)


def test_conversation_interface_is_async_on_the_reference_with_operation_results() -> None:
    """Every IncidentConversation method is a coroutine; all but create and find_own take the conversation reference."""
    methods = {
        name: getattr(api.IncidentConversation, name)
        for name in (
            "post",
            "set_purpose",
            "add_bookmark",
            "invite",
            "remove",
            "archive",
            "is_writable",
            "is_private",
            "set_topic",
            "create_canvas",
            "group_members",
            "members",
            "account_emails",
        )
    }

    create = inspect.signature(api.IncidentConversation.create)
    assert inspect.iscoroutinefunction(api.IncidentConversation.create)
    assert create.parameters["name"].annotation is api.ConversationName
    assert create.parameters["private"].kind is inspect.Parameter.KEYWORD_ONLY
    assert create.return_annotation == OperationResult[api.ConversationReference]
    find_own = inspect.signature(api.IncidentConversation.find_own)
    assert inspect.iscoroutinefunction(api.IncidentConversation.find_own)
    assert find_own.parameters["name"].annotation is api.ConversationName
    assert find_own.parameters["private"].kind is inspect.Parameter.KEYWORD_ONLY
    assert find_own.return_annotation == OperationResult[api.ConversationReference | None]
    assert inspect.signature(methods["group_members"]).return_annotation == OperationResult[tuple[str, ...]]
    assert inspect.signature(methods["members"]).return_annotation == OperationResult[tuple[str, ...]]
    assert inspect.signature(methods["account_emails"]).return_annotation == OperationResult[Mapping[str, str | None]]
    assert inspect.signature(methods["post"]).parameters["blocks"].kind is inspect.Parameter.KEYWORD_ONLY
    for method in methods.values():
        signature = inspect.signature(method)
        assert inspect.iscoroutinefunction(method)
        assert signature.parameters["conversation"].annotation is api.ConversationReference
    assert inspect.signature(methods["post"]).return_annotation == OperationResult[api.MessageReference]
    assert inspect.signature(methods["is_writable"]).return_annotation == OperationResult[bool]
    assert inspect.signature(methods["is_private"]).return_annotation == OperationResult[bool]
    assert inspect.signature(methods["invite"]).parameters["account_ids"].annotation == Sequence[str]
    assert inspect.signature(methods["remove"]).parameters["account_id"].annotation is str
    assert inspect.signature(api.conversation_is_writable).parameters["conversation"].annotation == (
        api.ConversationReference | None
    )


async def test_provider_returns_one_cached_reader_built_on_the_async_slack_read_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """The provider hands out a single reader that satisfies the interface and calls the shared async read client."""
    client = AsyncMock(spec=AsyncWebClient)
    client.conversations_info.return_value = {"ok": True, "channel": {"created": 1}}
    factory = MagicMock(return_value=client)
    monkeypatch.setattr(slack_adapter, "get_async_slack_web_client", factory)

    reader = api.get_incident_transcript_reader()

    assert isinstance(reader, api.IncidentTranscriptReader)
    assert api.get_incident_transcript_reader() is reader
    factory.assert_called_once_with()
    await reader.conversation_started_at(slack_conversation("C123"))
    client.conversations_info.assert_awaited_once_with(channel="C123")


def test_conversation_provider_reads_on_the_shared_client_and_writes_on_the_write_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One cached IncidentConversation, built once on the async read client and the rate-limit-only write handle."""
    reads, writes = MagicMock(name="reads"), MagicMock(name="writes")
    read_factory, write_factory = MagicMock(return_value=reads), MagicMock(return_value=writes)
    monkeypatch.setattr(slack_adapter, "get_async_slack_web_client", read_factory)
    monkeypatch.setattr(slack_adapter, "get_async_slack_write_client", write_factory)

    conversations = api.get_incident_conversation()

    assert isinstance(conversations, api.IncidentConversation)
    assert api.get_incident_conversation() is conversations
    read_factory.assert_called_once_with()
    write_factory.assert_called_once_with()


async def test_find_incident_for_conversation_answers_with_the_store_for_the_reference() -> None:
    """The command check every command calls asks the given store for the conversation reference it was handed."""
    incident = incident_on("C0INCIDENT", "7f0c3a52-3d0e-4d55-9a4e-6f1f2b9c0a11")
    asked: list[api.ConversationReference] = []

    class _RecordingStore(InMemoryIncidentStore):
        async def find_by_conversation(self, conversation: api.ConversationReference) -> OperationResult[api.Incident]:
            asked.append(conversation)
            return await super().find_by_conversation(conversation)

    store = _RecordingStore()
    store.seed(incident)

    result = await api.find_incident_for_conversation(store, slack_conversation("C0INCIDENT"))

    assert result.data == incident
    assert asked == [slack_conversation("C0INCIDENT")]


def test_status_update_store_signatures_carry_only_domain_types_and_operation_results() -> None:
    """No table, key or SDK shape crosses the store interface, so the storage contract can serve it later."""
    store = api.StatusUpdateStore

    def params(method: object) -> dict[str, object]:
        return {name: p.annotation for name, p in inspect.signature(method).parameters.items() if name != "self"}  # type: ignore[arg-type]

    assert params(store.append) == {"update": api.StatusUpdate}
    assert params(store.latest) == {"incident_id": str}
    assert params(store.list_for_incident) == {"incident_id": str}
    assert params(store.transition) == {"update": api.StatusUpdate, "expected_state": api.StatusUpdateState}
    assert inspect.signature(store.append).return_annotation == OperationResult[api.StatusUpdate]
    assert inspect.signature(store.latest).return_annotation == OperationResult[api.StatusUpdate | None]
    assert inspect.signature(store.list_for_incident).return_annotation == OperationResult[Sequence[api.StatusUpdate]]
    assert inspect.signature(store.transition).return_annotation == OperationResult[api.StatusUpdate]


def test_incident_store_signatures_carry_only_domain_types_and_operation_results() -> None:
    """No table, item or SDK shape crosses the store interface; its reads include the capped full read for batch jobs; its writes are create, attach_conversation, set_reference, the compare-and-set replace_reference and the field writes; the incident card's reference is read with list_bindings and written by the compare-and-set set_binding_card."""
    store = api.IncidentStore

    def params(method: object) -> dict[str, object]:
        return {name: p.annotation for name, p in inspect.signature(method).parameters.items() if name != "self"}  # type: ignore[arg-type]

    assert params(store.get) == {"incident_id": str}
    assert params(store.find_by_conversation) == {"conversation": api.ConversationReference}
    assert params(store.list_open) == {}
    assert params(store.list_open_page) == {"opened_before": datetime | None, "limit": int}
    assert params(store.read_all) == {"max_items": int}
    assert params(store.read_security_flag) == {"incident_id": str}
    assert inspect.signature(store.get).return_annotation == OperationResult[api.Incident]
    assert inspect.signature(store.find_by_conversation).return_annotation == OperationResult[api.Incident]
    assert inspect.signature(store.list_open).return_annotation == OperationResult[Sequence[api.Incident]]
    assert inspect.signature(store.list_open_page).return_annotation == OperationResult[api.OpenIncidentPage]
    assert inspect.signature(store.read_all).return_annotation == OperationResult[api.IncidentScan]
    assert inspect.signature(store.read_security_flag).return_annotation == OperationResult[bool]
    assert params(store.create) == {"incident": api.Incident}
    assert params(store.attach_conversation) == {"incident_id": str, "binding": api.IncidentBinding}
    assert params(store.set_reference) == {
        "incident_id": str,
        "kind": api.ReferenceKind,
        "reference": ResourceReference,
    }
    assert inspect.signature(store.create).return_annotation == OperationResult[api.Incident]
    assert inspect.signature(store.attach_conversation).return_annotation == OperationResult[api.Incident]
    assert inspect.signature(store.set_reference).return_annotation == OperationResult[api.Incident]
    assert params(store.replace_reference) == {
        "incident_id": str,
        "kind": api.ReferenceKind,
        "reference": ResourceReference | None,
        "expected_vendor_id": str | None,
    }
    assert inspect.signature(store.replace_reference).return_annotation == OperationResult[api.Incident]
    assert params(store.list_bindings) == {"incident_id": str}
    assert inspect.signature(store.list_bindings).return_annotation == OperationResult[Sequence[api.IncidentBinding]]
    assert params(store.set_binding_card) == {
        "binding": api.IncidentBinding,
        "card": api.MessageReference,
        "expected_message_id": str | None,
    }
    assert inspect.signature(store.set_binding_card).return_annotation == OperationResult[api.IncidentBinding]
    assert params(store.update_fields) == {
        "incident_id": str,
        "changes": api.IncidentChanges,
        "by": str,
        "at": datetime,
        "expected": Mapping[str, object] | None,
    }
    assert params(store.set_roles) == {"incident_id": str, "roles": Mapping[IncidentRole, str | None]}
    assert params(store.set_status) == {"incident_id": str, "status": IncidentStatus, "at": datetime}
    for write in (store.update_fields, store.set_roles, store.set_status):
        assert inspect.signature(write).return_annotation == OperationResult[api.Incident]
    assert sorted(name for name in vars(store) if not name.startswith("_")) == [
        "attach_conversation",
        "create",
        "find_by_conversation",
        "get",
        "list_bindings",
        "list_open",
        "list_open_page",
        "read_all",
        "read_security_flag",
        "replace_reference",
        "set_binding_card",
        "set_reference",
        "set_roles",
        "set_status",
        "update_fields",
    ]


INCIDENT_STORE_METHODS = (
    "get",
    "find_by_conversation",
    "list_open",
    "list_open_page",
    "read_all",
    "read_security_flag",
    "create",
    "attach_conversation",
    "list_bindings",
    "set_binding_card",
    "set_reference",
    "update_fields",
    "set_roles",
    "set_status",
)
STATUS_UPDATE_STORE_METHODS = ("append", "latest", "list_for_incident", "transition")


@pytest.mark.parametrize(
    ("store", "methods"),
    [
        (api.IncidentStore, INCIDENT_STORE_METHODS),
        (RecordIncidentStore, INCIDENT_STORE_METHODS),
        (InMemoryIncidentStore, INCIDENT_STORE_METHODS),
        (api.StatusUpdateStore, STATUS_UPDATE_STORE_METHODS),
        (RecordStatusUpdateStore, STATUS_UPDATE_STORE_METHODS),
        (InMemoryStatusUpdateStore, STATUS_UPDATE_STORE_METHODS),
    ],
    ids=lambda value: getattr(value, "__name__", "methods"),
)
def test_the_stores_their_adapters_and_fakes_are_async(store: type, methods: tuple[str, ...]) -> None:
    """The stores are consumed from async code, so every method is a coroutine (outbound-clients.md async-port rule)."""
    assert [name for name in methods if not inspect.iscoroutinefunction(getattr(store, name))] == []


def test_the_command_check_is_async() -> None:
    assert inspect.iscoroutinefunction(api.find_incident_for_conversation)


def test_core_is_not_a_plugin() -> None:
    """Core has no inbound handlers and registers nothing: no entrypoints directory and no hookimpl in its package module."""
    package_dir = Path(core.__file__).parent

    assert not (package_dir / "entrypoints").exists()
    assert not (package_dir / "platforms").exists()
    assert [name for name, value in vars(core).items() if hasattr(value, f"{PLUGIN_NAMESPACE}_impl")] == []
