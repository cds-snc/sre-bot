"""The stale nudge's registration as a leased daily job, and one run of it through its scope.

The hookimpl is called with a recording registry over a fake scope opener; the settings
come from the installed ci files with environment overrides. The run goes through the
in-memory records and conversation, so the notice posted is what the job would post. The
scope's EnabledPlugins lists the loaded plugins, so a run shows the schedule button only
while incident.postmortem, which answers it, is loaded.
"""

import asyncio
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest

from contracts.operations.result import OperationResult
from contracts.services import ServiceScopeOpener
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation
from features.incident.core.api import ConversationReference
from features.incident.response import plugin, providers
from features.incident.response.settings import get_incident_response_settings
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.incident import (
    SLACK_TENANT,
    incident_scopes,
    record_incident_store,
    seed_legacy_incident,
    slack_conversation,
)

pytestmark = pytest.mark.unit

CHANNEL_ID = "C0STALE"


@dataclass(frozen=True)
class _Daily:
    job_name: str
    schedule: str
    job: Callable[[], None]
    lease_ttl: timedelta | None


class _Registry:
    def __init__(self, scopes: ServiceScopeOpener) -> None:
        self.daily: list[_Daily] = []
        self._scopes = scopes

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return self._scopes

    def register_daily(
        self, *, job_name: str, schedule: str, job: Callable[[], None], lease_ttl: timedelta | None = None
    ) -> None:
        self.daily.append(_Daily(job_name, schedule, job, lease_ttl))

    def register_interval(
        self, *, job_name: str, every: timedelta, job: Callable[[], None], lease_ttl: timedelta | None = None
    ) -> None:
        raise AssertionError(f"unexpected interval job {job_name}")


@pytest.fixture(autouse=True)
def _fresh_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for key in ("UPGRADE_MODE", "STALE_NUDGE_SCHEDULE", "STALE_AFTER_DAYS", "STALE_NUDGE_LEASE_TTL_SECONDS"):
        monkeypatch.delenv(f"INCIDENT_RESPONSE__{key}", raising=False)
    get_incident_response_settings.cache_clear()
    yield
    get_incident_response_settings.cache_clear()


def _register(records: InMemoryRecordStore | None = None, *, plugins: tuple[str, ...] | None = None) -> _Daily:
    registry = _Registry(incident_scopes(records, plugins=plugins))
    plugin.register_background_jobs(registry)
    [job] = registry.daily
    return job


def test_the_job_keeps_its_name_schedule_and_lease_so_both_versions_share_one_lease() -> None:
    job = _register()

    assert (job.job_name, job.schedule, job.lease_ttl) == ("notify_stale_incident_channels", "16:00", timedelta(seconds=1800))
    assert (job.job.__module__, job.job.__name__) == ("features.incident.response.plugin", "notify_stale_incident_channels")


def test_the_schedule_and_lease_are_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INCIDENT_RESPONSE__STALE_NUDGE_SCHEDULE", "09:30")
    monkeypatch.setenv("INCIDENT_RESPONSE__STALE_NUDGE_LEASE_TTL_SECONDS", "600")

    job = _register()

    assert (job.schedule, job.lease_ttl) == ("09:30", timedelta(seconds=600))


class _Quiet:
    async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
        return OperationResult.success(False)


def _stale_incident(monkeypatch: pytest.MonkeyPatch) -> tuple[InMemoryRecordStore, InMemoryIncidentConversation]:
    """One open incident declared five days ago on a quiet channel, with the nudge's providers faked."""
    monkeypatch.setenv("INCIDENT_RESPONSE__STALE_AFTER_DAYS", "3")
    declared = datetime.now(UTC) - timedelta(days=5)
    records = InMemoryRecordStore()
    seed_legacy_incident(
        records,
        CHANNEL_ID,
        incident_id="inc-1",
        created_at=str(declared.timestamp()),
        open_bucket="OPEN",
        opened_at=declared.isoformat(),
    )
    conversations = InMemoryIncidentConversation(tenant=SLACK_TENANT, open_ids=[CHANNEL_ID])

    class _Events:
        async def send(self, event: str, message: Any) -> None:
            return None

    monkeypatch.setattr(providers, "incident_conversation", lambda: conversations)
    monkeypatch.setattr(providers, "incident_transcript_reader", _Quiet)
    monkeypatch.setattr(providers, "response_event_sink", _Events)
    return records, conversations


@pytest.mark.parametrize(
    ("plugins", "buttons"),
    [
        pytest.param(
            ("incident.response", "incident.postmortem"),
            ["incident.response.archive", "incident.postmortem.schedule", "incident.response.ignore"],
            id="postmortem-loaded",
        ),
        pytest.param(("incident.response",), ["incident.response.archive", "incident.response.ignore"], id="postmortem-off"),
    ],
)
def test_a_run_shows_the_schedule_button_only_while_incident_postmortem_is_loaded(
    monkeypatch: pytest.MonkeyPatch, plugins: tuple[str, ...], buttons: list[str]
) -> None:
    records, conversations = _stale_incident(monkeypatch)

    _register(records, plugins=plugins).job()

    [blocks] = conversations.blocks_in(slack_conversation(CHANNEL_ID))
    [actions] = [block for block in blocks if block["type"] == "actions"]
    assert [button["action_id"] for button in cast(list[dict[str, Any]], actions["elements"])] == buttons


def test_a_run_posts_the_notice_with_the_configured_days(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INCIDENT_RESPONSE__STALE_AFTER_DAYS", "3")
    declared = datetime.now(UTC) - timedelta(days=5)
    records = InMemoryRecordStore()
    seed_legacy_incident(
        records,
        CHANNEL_ID,
        incident_id="inc-1",
        created_at=str(declared.timestamp()),
        open_bucket="OPEN",
        opened_at=declared.isoformat(),
    )
    assert asyncio.run(record_incident_store(records).list_open()).data
    conversations = InMemoryIncidentConversation(tenant=SLACK_TENANT, open_ids=[CHANNEL_ID])

    class _Quiet:
        async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
            return OperationResult.success(False)

    class _Events:
        sent: list[Any] = []

        async def send(self, event: str, message: Any) -> None:
            self.sent.append((event, message))

    monkeypatch.setattr(providers, "incident_conversation", lambda: conversations)
    monkeypatch.setattr(providers, "incident_transcript_reader", _Quiet)
    monkeypatch.setattr(providers, "response_event_sink", _Events)

    _register(records).job()

    [post] = conversations.posts_in(slack_conversation(CHANNEL_ID))
    assert "3 days" in post
    assert "3 jours" in post
    assert _Events.sent == [("sent_stale_channel_notification", {"incident_id": "inc-1", "conversation_id": CHANNEL_ID})]
