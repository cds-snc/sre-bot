"""Behavior tests for Google calls of the incident core made at the same time.

A declare awaits the report copy, the video call create and the placement's schedule
read at once (each adapter runs its blocking request in a worker thread). The Google
gateway's ``build`` is replaced by a recorder that notes each service it hands back
with the http it was given and the thread that asked; it waits at a barrier until all
three are being built, so the test only passes when the three requests run at the
same time, then answers with a ``MagicMock`` service. The gateway's own credential
source is replaced by fake credentials, so each http is the one the gateway builds.
The assertions read identities: httplib2.Http is not thread-safe, so no service and no
http may be shared between the calls (decisions/outbound-clients.md, Threads).
"""

import asyncio
import threading
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from contracts.workplace import WorkplaceSystem
from features.incident.common.settings import IncidentCoreSettings
from features.incident.core.adapters import google_docs, google_meet
from features.incident.core.adapters.legacy_schedule import GoogleDrivePlacementScheduleLookup
from features.incident.core.api import ReportPlacement
from integrations.google_workspace import client as google_client
from integrations.google_workspace.client import KeyCredentialSource

pytestmark = pytest.mark.unit

TENANT = "C0GOOGLE"
PLACEMENT = ReportPlacement(system=WorkplaceSystem.GOOGLE, tenant=TENANT, vendor_id="F0PAYMENTS", label="Payments")
CALLS = 3
BARRIER_TIMEOUT_S = 5.0


class FakeCredentials:
    def with_scopes(self, scopes: list[str]) -> FakeCredentials:
        return self

    def with_subject(self, subject: str) -> FakeCredentials:
        return self


def _credentials() -> Any:
    """Fake credentials, typed as the library's for the gateway's credential source."""
    return FakeCredentials()


def _service() -> MagicMock:
    """A service whose Drive copy, Drive read and Meet create each answer with a complete payload."""
    service = MagicMock()
    service.files.return_value.copy.return_value.execute.return_value = {"id": "D0REPORT", "name": "Payments down"}
    service.files.return_value.get.return_value.execute.return_value = {"appProperties": {"genie_schedule": "sched-1"}}
    service.spaces.return_value.create.return_value.execute.return_value = {
        "name": "spaces/call-1",
        "meetingUri": "https://meet.google.com/call-1",
    }
    return service


@pytest.fixture
def builds(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Record every service the gateway builds, with its http and the thread that asked for it."""
    built: list[dict[str, Any]] = []
    lock = threading.Lock()
    barrier = threading.Barrier(CALLS, timeout=BARRIER_TIMEOUT_S)
    settings = SimpleNamespace(
        tenant=SimpleNamespace(customer_id=TENANT, delegated_user_email="sre-bot@example.com"),
        api_num_retries=0,
        api_timeout_seconds=10.0,
    )

    def recording_build(api_name: str, api_version: str, **kwargs: Any) -> MagicMock:
        service = _service()
        with lock:
            built.append({"api": api_name, "service": service, "http": kwargs["http"], "thread": threading.get_ident()})
        barrier.wait()
        return service

    monkeypatch.setattr(google_client, "get_google_workspace_settings", lambda: settings)
    monkeypatch.setattr(google_client, "credential_source", lambda tenant: KeyCredentialSource(_credentials()))
    monkeypatch.setattr(google_client, "build", recording_build)
    monkeypatch.setattr(google_docs, "get_google_workspace_settings", lambda: settings)
    monkeypatch.setattr(google_meet, "get_google_workspace_settings", lambda: settings)
    monkeypatch.setattr(
        google_docs,
        "get_incident_core_settings",
        lambda: IncidentCoreSettings(folder_id="F0INCIDENTS", report_template_id="T0TEMPLATE"),
    )
    return built


async def test_the_report_copy_video_call_create_and_schedule_read_run_at_once_each_on_its_own_service_and_http(
    builds: list[dict[str, Any]],
) -> None:
    copied, created, schedule = await asyncio.gather(
        google_docs.GoogleDocsIncidentReport().create_from_template("Payments down", PLACEMENT),
        google_meet.GoogleMeetVideoCall().create(),
        GoogleDrivePlacementScheduleLookup().schedule_for(PLACEMENT),
    )

    assert copied.is_success and created.is_success and schedule.is_success
    assert sorted(build["api"] for build in builds) == ["drive", "drive", "meet"]
    assert len({id(build["service"]) for build in builds}) == CALLS
    assert len({id(build["http"]) for build in builds}) == CALLS
    assert len({id(build["http"].http) for build in builds}) == CALLS
    assert len({build["thread"] for build in builds}) == CALLS
    assert threading.get_ident() not in {build["thread"] for build in builds}
