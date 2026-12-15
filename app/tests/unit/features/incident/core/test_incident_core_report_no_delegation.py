"""The incident Google adapter acts as the bot: no delegation subject, no credentials of its own.

Every Docs, Drive and Meet service the adapters build goes through the Google Workspace
gateway factories with scopes only, so who the calls run as stays the gateway's
decision (decisions/workplace-systems.md; TASK-181 decides delegation). The
factories are replaced by recorders that fail on any argument but ``scopes``,
then each report operation, each Drive function and the video call create run once. A source scan
pins that no module under ``core/adapters`` imports Google's credential packages.
"""

import ast
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import IncidentCoreSettings
from features.incident.core.adapters import google_docs, google_meet
from features.incident.core.api import MessageReference, ReportReference, SectionDraft, TimelineEntry
from features.incident.postmortem.domain import DEFAULT_REPORT_PROFILE, draft_body

pytestmark = pytest.mark.unit

ADAPTERS_DIR = Path(google_docs.__file__).parent
REPORT = ReportReference(system=WorkplaceSystem.GOOGLE, tenant="C0GOOGLE", vendor_id="D0REPORT")
MESSAGE = MessageReference(
    system=WorkplaceSystem.SLACK,
    tenant="T0SLACK",
    conversation_id="C123",
    message_id="1759435320.000100",
    url="https://example.slack.com/archives/C123/p1759435320000100",
)


class _ScopesOnly:
    """A gateway factory stand-in that records each call and refuses anything but ``scopes``."""

    def __init__(self, service: MagicMock) -> None:
        self.calls: list[dict[str, Any]] = []
        self._service = service

    def __call__(self, *args: Any, **kwargs: Any) -> MagicMock:
        assert not args, f"positional arguments {args!r}"
        assert set(kwargs) == {"scopes"}, f"called with {sorted(kwargs)}"
        self.calls.append(kwargs)
        return self._service


@pytest.fixture
def factories(monkeypatch: pytest.MonkeyPatch) -> list[_ScopesOnly]:
    docs = MagicMock()
    docs.documents.return_value.get.return_value.execute.return_value = {"revisionId": "r1", "body": {"content": []}}
    drive = MagicMock()
    drive.files.return_value.list.return_value.execute.return_value = {"files": []}
    drive.files.return_value.list_next.return_value = None
    drive.files.return_value.copy.return_value.execute.return_value = {"id": "D0NEW", "name": "n"}
    drive.files.return_value.create.return_value.execute.return_value = {"id": "F0NEW", "name": "n"}
    drive.files.return_value.get.return_value.execute.return_value = {"id": "D0REPORT", "name": "n", "parents": ["F0"]}
    drive.files.return_value.update.return_value.execute.return_value = {"id": "D0REPORT"}
    meet = MagicMock()
    meet.spaces.return_value.create.return_value.execute.return_value = {"name": "spaces/a", "meetingUri": "https://m/a"}
    recorders = [_ScopesOnly(docs), _ScopesOnly(docs), _ScopesOnly(drive), _ScopesOnly(meet)]
    monkeypatch.setattr(google_docs, "get_docs_service", recorders[0])
    monkeypatch.setattr(google_docs.google_workspace_client, "get_docs_service", recorders[1])
    monkeypatch.setattr(google_docs.google_workspace_client, "get_drive_service", recorders[2])
    monkeypatch.setattr(google_meet, "get_meet_service", recorders[3])
    monkeypatch.setattr(
        google_meet, "get_google_workspace_settings", lambda: SimpleNamespace(tenant=SimpleNamespace(customer_id="C0GOOGLE"))
    )
    monkeypatch.setattr(
        google_docs, "get_incident_core_settings", lambda: IncidentCoreSettings(folder_id="F0", report_template_id="T0")
    )
    monkeypatch.setattr(
        google_docs, "get_google_workspace_settings", lambda: SimpleNamespace(tenant=SimpleNamespace(customer_id="C0GOOGLE"))
    )
    return recorders


async def test_every_report_operation_builds_its_services_with_scopes_only(factories: list[_ScopesOnly]) -> None:
    report = google_docs.GoogleDocsIncidentReport()

    await report.create_from_template("Incident")
    await report.replace_placeholders(REPORT, {"a": "b"})
    await report.read_sections(REPORT, DEFAULT_REPORT_PROFILE)
    await report.write_draft_copy(REPORT, [draft_body(SectionDraft("Summary", "x", True), {})], (), DEFAULT_REPORT_PROFILE)
    await report.append_timeline_entry(
        REPORT, TimelineEntry("I0", "e1", datetime(2025, 10, 2, tzinfo=UTC), "Jane Doe", "first", MESSAGE)
    )
    await report.remove_timeline_entry(REPORT, MESSAGE)

    assert sum(len(factory.calls) for factory in factories) >= 6


def test_every_drive_function_builds_its_service_with_scopes_only(factories: list[_ScopesOnly]) -> None:
    google_docs.list_child_folders("F0")
    google_docs.create_folder("name", "F0")
    google_docs.create_document_from_template("name", "F0", "T0")
    google_docs.add_metadata("D0", "k", "v")
    google_docs.delete_metadata("D0", "k")
    google_docs.get_metadata("D0")

    assert len(factories[2].calls) >= 6


async def test_video_call_builds_its_service_with_scopes_only(factories: list[_ScopesOnly]) -> None:
    await google_meet.GoogleMeetVideoCall().create()
    google_meet.create_space()

    assert len(factories[3].calls) == 2


def test_no_core_adapter_imports_google_credential_packages() -> None:
    offenders: list[str] = []
    for path in sorted(ADAPTERS_DIR.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            offenders += [
                f"{path.name}: {name}" for name in names if name.split(".")[:2] in (["google", "oauth2"], ["google", "auth"])
            ]

    assert offenders == []
