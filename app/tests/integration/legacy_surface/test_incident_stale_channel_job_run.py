"""Pins what the daily stale incident channel job does on the Slack Web API.

The job is the one incident.response registers, run over an in-memory record store
holding the open incidents, with the core Slack adapters on real async clients. The
Slack Web API is faked at ``AsyncWebClient.api_call`` with per-channel history, and the
Sentinel sender is recorded. Assertions are on the messages posted, the channels joined
and the Sentinel events, never on logging or helpers.

Named changes, each cited where a pin was edited: candidates are open records, not public
channels by name (N4, kind b; the listing-page, failed-listing and name-pattern pins ended
with the listing); the notice is Block Kit (N5, kind b); the Sentinel message holds ids
only (N7, kind b).
"""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from slack_sdk.web.async_client import AsyncWebClient

from features.incident.core.adapters.slack import SlackIncidentConversation, SlackIncidentTranscriptReader
from features.incident.response import plugin, providers
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.factories.incident import SLACK_TENANT, incident_scopes, seed_legacy_incident
from tests.integration.legacy_surface.conftest import RoutedSlackEdges

pytestmark = pytest.mark.integration

USER_MESSAGE = {"type": "message", "text": "still working on it", "team": "T0TEAM", "user": "U0USER"}
BOT_MESSAGE = {"type": "message", "subtype": "bot_message", "text": "reminder", "bot_id": "B0BOT"}


class StaleJob:
    """The registered job, the records it reads and the Slack and Sentinel edges it reached."""

    def __init__(self, edges: RoutedSlackEdges) -> None:
        self.edges = edges
        self.records = InMemoryRecordStore()
        self.service_scopes = incident_scopes(self.records)
        self._job: Callable[[], None] | None = None
        plugin.register_background_jobs(self)

    def register_daily(self, *, job_name: str, job: Callable[[], None], **_: Any) -> None:
        assert job_name == "notify_stale_incident_channels"
        self._job = job

    def register_interval(self, **_: Any) -> None:
        raise AssertionError("only the daily job is registered")

    def incident(self, channel_id: str, age_days: float) -> None:
        declared = datetime.now(UTC) - timedelta(days=age_days)
        seed_legacy_incident(
            self.records,
            channel_id,
            incident_id=f"inc-{channel_id}",
            created_at=str(declared.timestamp()),
            open_bucket="OPEN",
            opened_at=declared.isoformat(),
        )

    def run(self) -> None:
        assert self._job is not None
        self._job()

    def posts(self) -> list[dict[str, Any]]:
        return self.edges.client.calls_to("chat_postMessage")

    def posted_channels(self) -> list[str]:
        return [call["channel"] for call in self.posts()]


@pytest.fixture
def stale_job(routed_slack_client: RoutedSlackEdges, monkeypatch: pytest.MonkeyPatch) -> Iterator[StaleJob]:
    client = AsyncWebClient(token="xoxb-test")
    conversation = SlackIncidentConversation(client, client, tenant=SLACK_TENANT)
    monkeypatch.setattr(providers, "incident_conversation", lambda: conversation)
    monkeypatch.setattr(providers, "incident_transcript_reader", lambda: SlackIncidentTranscriptReader(client))
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield StaleJob(routed_slack_client)
    reset_translation_service()


def history(*messages: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "messages": list(messages)}


def test_quiet_old_incident_channel_gets_one_bilingual_notice_with_three_buttons(stale_job: StaleJob) -> None:
    """A channel past 14 days with no user message is nudged once with the archive, retro and ignore buttons."""
    stale_job.incident("C0STALE", age_days=20)

    stale_job.run()

    posts = stale_job.posts()
    assert len(posts) == 1
    assert posts[0]["channel"] == "C0STALE"
    assert "14 days" in posts[0]["text"]
    assert "14 jours" in posts[0]["text"]
    # Named change N5 (kind b, decisions/transport-slack.md): Block Kit, one action id per button owner.
    assert "attachments" not in posts[0]
    [actions] = [block for block in posts[0]["blocks"] if block["type"] == "actions"]
    assert [button["action_id"] for button in actions["elements"]] == [
        "incident.response.archive",
        "incident.postmortem.schedule",
        "incident.response.ignore",
    ]


def test_nudge_is_recorded_as_a_sentinel_event_naming_the_channel(stale_job: StaleJob) -> None:
    """Each nudge emits sent_stale_channel_notification carrying the nudged channel."""
    stale_job.incident("C0STALE", age_days=20)

    stale_job.run()

    assert len(stale_job.edges.sentinel_events) == 1
    event = stale_job.edges.sentinel_events[0]
    assert event["event"] == "sent_stale_channel_notification"
    # Named change N7 (kind b, decisions/observability.md): ids only, no channel object.
    assert event["message"] == {"incident_id": "inc-C0STALE", "conversation_id": "C0STALE"}


def test_incident_channel_younger_than_fourteen_days_is_not_nudged(stale_job: StaleJob) -> None:
    """A quiet incident declared 3 days ago is not stale yet."""
    stale_job.incident("C0NEW", age_days=3)

    stale_job.run()

    assert stale_job.posted_channels() == []


def test_incident_channel_with_a_recent_user_message_is_not_nudged(stale_job: StaleJob) -> None:
    """A user message in the 14-day window keeps an old channel from being nudged."""
    stale_job.incident("C0BUSY", age_days=30)
    stale_job.edges.client.history_by_channel["C0BUSY"] = history(BOT_MESSAGE, USER_MESSAGE)

    stale_job.run()

    assert stale_job.posted_channels() == []
    assert stale_job.edges.sentinel_events == []


def test_window_holding_only_bot_messages_still_counts_as_stale(stale_job: StaleJob) -> None:
    """Bot messages are not user activity, so the channel is nudged."""
    stale_job.incident("C0BOTS", age_days=30)
    stale_job.edges.client.history_by_channel["C0BOTS"] = history(BOT_MESSAGE, BOT_MESSAGE)

    stale_job.run()

    assert stale_job.posted_channels() == ["C0BOTS"]


def test_only_the_stale_channels_among_several_are_nudged_once_each(stale_job: StaleJob) -> None:
    """With a mix of quiet and busy channels, each quiet one gets exactly one post."""
    for channel_id, age_days in (("C0TWO", 40), ("C0ONE", 20), ("C0BUSY", 21)):
        stale_job.incident(channel_id, age_days=age_days)
    stale_job.edges.client.history_by_channel["C0BUSY"] = history(USER_MESSAGE)

    stale_job.run()

    assert sorted(stale_job.posted_channels()) == ["C0ONE", "C0TWO"]


def test_each_candidate_channel_is_joined_before_its_history_is_read(stale_job: StaleJob) -> None:
    """The bot joins an old incident channel, then reads its history."""
    stale_job.incident("C0STALE", age_days=20)

    stale_job.run()

    # Named change N4 (kind b): membership is read first, since Slack refuses a join of a private channel.
    sequence = [
        (name, kwargs["channel"])
        for name, kwargs in stale_job.edges.client.calls
        if name in ("conversations_join", "conversations_history")
    ]
    assert sequence == [("conversations_join", "C0STALE"), ("conversations_history", "C0STALE")]


def test_a_second_run_the_same_day_posts_nothing_more(stale_job: StaleJob) -> None:
    """Two runs close together, as two replicas would run them, leave one notice and one event."""
    stale_job.incident("C0STALE", age_days=20)

    stale_job.run()
    stale_job.run()

    assert stale_job.posted_channels() == ["C0STALE"]
    assert len(stale_job.edges.sentinel_events) == 1


def test_workspace_without_open_incidents_posts_nothing(stale_job: StaleJob) -> None:
    """No open incident produces no posts and no events."""
    stale_job.run()

    assert stale_job.posted_channels() == []
    assert stale_job.edges.sentinel_events == []
