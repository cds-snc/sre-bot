"""Pinning tests for the Slack commands registered on the Slack provider at startup.

Each test sends a form-encoded slash command through ``slack_bolt.App.dispatch``
on the harness app and asserts only what Slack and the backing services
observe: the HTTP ack, the message posted to ``response_url``, and the calls
made on faked Web API and service seams. Nothing asserts on hookimpl or
handler signatures, so the tests keep passing when registration moves to a
different contract as long as the user-facing behaviour is unchanged.
"""

from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from capabilities.ai_writing.adapters.in_memory import InMemoryAIWriter
from capabilities.oncall import providers as oncall_providers
from capabilities.oncall.adapters.in_memory import InMemoryOnCallLookup
from capabilities.oncall.api import (
    ROTATIONS,
    Account,
    OnCallPerson,
    Rotation,
    Schedule,
    SchedulePurpose,
    ScheduleReference,
    Shift,
)
from contracts.operations import OperationResult, OperationStatus
from features.incident.postmortem.domain import DraftedDocument
from features.incident.postmortem.service import report as incident_report_service
from features.incident.response import plugin as incident_response_plugin
from features.incident.response import providers as incident_response_providers
from packages.access.sync.interactions import slack as access_sync_slack
from packages.access.sync.interactions.ingress import EnqueuedJob
from packages.geolocate.platforms import slack as geolocate_slack
from packages.rant.service import format_rant
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service
from tests.factories.incident import seed_legacy_incident
from tests.factories.slack_bolt import FakeSlackClient

from .conftest import CHANNEL_ID, RESPONSE_URL, TRIGGER_ID, USER_ID, SlackCommandHarness, build_harness

pytestmark = pytest.mark.integration


class Recorder:
    """Callable fake that records its arguments and returns a fixed value."""

    def __init__(self, returns: Any = None) -> None:
        self.returns = returns
        self.calls: list[dict[str, Any]] = []

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append({"args": args, **kwargs})
        return self.returns


class AsyncRecorder(Recorder):
    """Async variant of ``Recorder`` for coroutine service functions."""

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        return super().__call__(*args, **kwargs)


def only_response(harness: SlackCommandHarness) -> dict[str, Any]:
    """The single message the command posted back to its response_url."""
    assert len(harness.responses) == 1, harness.responses
    response = harness.responses[0]
    assert response["url"] == RESPONSE_URL
    return response


# --- registration -----------------------------------------------------------


def test_each_root_slash_command_is_registered_once(slack_command_harness: SlackCommandHarness) -> None:
    """Every hookimpl command hangs off /sre, /rant or /incident (incident.response's declare), each wired to Bolt once.

    A duplicate would mean two registration paths for one command, which Bolt
    resolves silently by first match.
    """
    prefix = slack_command_harness.command_prefix

    counts = Counter(slack_command_harness.app.registered_commands)

    assert counts == Counter({f"/{prefix}sre": 1, f"/{prefix}rant": 1, f"/{prefix}incident": 1})


REGISTERED_COMMAND_TREE: dict[str, bool] = {
    "incident": False,
    "rant": False,
    "sre": True,
    "sre.access": False,
    "sre.access.sync": False,
    "sre.access.sync.platform": False,
    "sre.access.sync.status": False,
    "sre.access.sync.user": False,
    "sre.dev": False,
    "sre.dev.google": False,
    "sre.dev.slack": False,
    "sre.geolocate": False,
    "sre.incident": False,
    "sre.incident.close": False,
    "sre.incident.draft": False,
    "sre.incident.members": False,
    "sre.incident.schedule": False,
    "sre.incident.roles": False,
    "sre.incident.roles.manage": False,
    "sre.incident.show": False,
    "sre.incident.status": False,
    "sre.incident.status.update": False,
    "sre.incident.status-update": False,
    "sre.incident.summarize": False,
    "sre.rotations": False,
    "sre.rotations.swap": False,
    "sre.rotations.timeoff": False,
    "sre.rotations.timeoff.add": False,
    "sre.rotations.timeoff.list": False,
    "sre.rotations.timeoff.remove": False,
    "sre.rotations.view": False,
    "sre.version": False,
    "sre.webhooks": False,
}


def test_registered_command_tree_is_unchanged(slack_command_harness: SlackCommandHarness) -> None:
    """The provider holds exactly the pinned command paths, each with its auto-generated flag.

    The literal is the whole tree, so an added, lost or replaced node fails
    the test, including the legacy /sre incident handler being shadowed by
    the auto-generated parent of its draft, summarize, roles, status and status-update children.
    """
    commands = slack_command_harness.provider._commands

    tree = {full_path: command.is_auto_generated for full_path, command in commands.items()}

    assert tree == REGISTERED_COMMAND_TREE
    assert commands["sre.incident"].legacy_mode is True


def test_command_prefix_is_applied_to_root_slash_commands(
    monkeypatch: pytest.MonkeyPatch, transcript_reader_client: FakeSlackClient
) -> None:
    """A configured prefix renames the slash commands Slack routes to the app."""
    harness = build_harness(monkeypatch, "dev-", transcript_reader_client)

    response = harness.dispatch("sre", "version")

    assert sorted(harness.app.registered_commands) == ["/dev-incident", "/dev-rant", "/dev-sre"]
    assert response.status == 200
    assert only_response(harness)["text"].startswith("🤖 SRE Bot version:")


# --- modules/sre ------------------------------------------------------------


def test_sre_incident_subcommand_forwards_to_incident_helper(
    slack_command_harness: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/sre incident passes its arguments and invoker to the legacy incident helper once.

    The helper is faked because it reads Google Drive and DynamoDB; whatever
    it responds with is relayed ephemerally.
    """
    helper_calls: list[dict[str, Any]] = []

    def fake_handle_incident_command(args: list[str], client: Any, body: dict[str, Any], respond: Any, ack: Any) -> None:
        helper_calls.append({"args": args, "body": body})
        respond(text="incident help")

    monkeypatch.setattr("modules.sre.platforms.slack.incident_helper.handle_incident_command", fake_handle_incident_command)

    response = slack_command_harness.dispatch("sre", "incident products")

    assert response.status == 200
    assert only_response(slack_command_harness) == {
        "url": RESPONSE_URL,
        "text": "incident help",
        "response_type": "ephemeral",
    }
    assert len(helper_calls) == 1
    assert helper_calls[0]["args"] == ["products"]
    assert helper_calls[0]["body"]["user_id"] == USER_ID
    assert helper_calls[0]["body"]["channel_id"] == CHANNEL_ID


# --- modules/dev ------------------------------------------------------------


def test_dev_group_acks_and_lists_its_subcommands(slack_command_harness: SlackCommandHarness) -> None:
    """/sre dev is a grouping node: it acks and answers with its subcommand help.

    The help offers google and slack only; no incident subcommand is offered.
    """
    response = slack_command_harness.dispatch("sre", "dev")

    assert response.status == 200
    reply = only_response(slack_command_harness)
    assert reply["response_type"] == "ephemeral"
    for subcommand in ("google", "slack"):
        assert f"/sre dev {subcommand}" in reply["text"]
    for retired in ("incident", "add-incident", "load-incidents", "stale"):
        assert f"/sre dev {retired}" not in reply["text"]


def test_dev_leaf_outside_the_development_environment_is_refused(
    slack_command_harness: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/sre dev google outside dev or local answers with a refusal and calls nothing.

    The environment is the only stubbed input; the refusal proves the dev leaf
    is registered and dispatched, without reaching its Google handler.
    """
    monkeypatch.setattr("modules.dev.platforms.slack.host_info", lambda: SimpleNamespace(environment="production"))

    response = slack_command_harness.dispatch("sre", "dev google")

    assert response.status == 200
    reply = only_response(slack_command_harness)
    assert reply["response_type"] == "ephemeral"
    assert reply["text"] == "This command is only available in the development environment."


# --- packages/rant ----------------------------------------------------------


def test_rant_posts_uppercase_message_as_the_invoking_user(slack_command_harness: SlackCommandHarness) -> None:
    """/rant posts the shouted text once under the invoker's name and avatar."""
    slack_command_harness.client.replies["users_info"] = {
        "ok": True,
        "user": {"profile": {"display_name": "Ada", "image_72": "https://avatars.test/ada.png"}},
    }

    response = slack_command_harness.dispatch("rant", "deploys keep failing")

    assert response.status == 200
    assert only_response(slack_command_harness) == {"url": RESPONSE_URL, "text": "✅ Ranted.", "response_type": "ephemeral"}
    assert slack_command_harness.client.calls_to("chat_postMessage") == [
        {
            "channel": CHANNEL_ID,
            "text": format_rant("deploys keep failing"),
            "username": "Ada",
            "icon_url": "https://avatars.test/ada.png",
        }
    ]


def test_rant_without_text_replies_with_usage_and_posts_nothing(slack_command_harness: SlackCommandHarness) -> None:
    """An empty /rant only explains the usage."""
    response = slack_command_harness.dispatch("rant", "")

    assert response.status == 200
    assert only_response(slack_command_harness)["text"] == "Usage: `/rant <text>` — shout a message in bold uppercase."
    assert slack_command_harness.client.calls_to("chat_postMessage") == []


# --- capabilities/oncall (was packages/user_rotations) ----------------------


class FakeUserRotationsService(InMemoryOnCallLookup):
    """In-memory on-call lookup seeded with one rotation's shifts; records each schedule handle read."""

    def __init__(self, shifts: list[Shift] | None) -> None:
        schedules: dict[ScheduleReference, Schedule] = {}
        if shifts is not None:
            reference = ScheduleReference(ROTATIONS, "sre-oncall")
            rotation = Rotation("SRE on-call", tuple(shift.person for shift in shifts), 1, shifts[0].start)
            schedules[reference] = Schedule(reference, "SRE on-call", (rotation,), tuple(shifts), purpose=SchedulePurpose.ON_CALL)
        super().__init__(schedules=schedules)
        self.handles: list[str] = []

    async def get_schedule(self, reference: ScheduleReference, *, horizon_weeks: int = 12) -> OperationResult[Schedule]:
        self.handles.append(reference.id)
        return await super().get_schedule(reference, horizon_weeks=horizon_weeks)


def test_rotations_view_opens_a_modal_with_the_rotation_shifts(
    slack_command_harness: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/sre rotations view <handle> reads the rotation once and opens one modal."""
    shift = Shift(
        person=OnCallPerson(email=None, account=Account("slack", None, "U0ONCALL")),
        start=datetime(2026, 9, 28, tzinfo=UTC),
        end=datetime(2026, 10, 5, tzinfo=UTC),
    )
    service = FakeUserRotationsService([shift])
    monkeypatch.setattr(oncall_providers, "build_oncall_lookup", lambda services, settings=None: service)

    response = slack_command_harness.dispatch("sre", "rotations view sre-oncall")

    assert response.status == 200
    assert service.handles == ["sre-oncall"]
    modal_calls = slack_command_harness.client.calls_to("views_open")
    assert len(modal_calls) == 1
    assert modal_calls[0]["trigger_id"] == TRIGGER_ID
    assert "<@U0ONCALL>" in str(modal_calls[0]["view"])
    assert only_response(slack_command_harness) == {"url": RESPONSE_URL, "text": "", "response_type": "ephemeral"}


def test_rotations_view_for_unknown_handle_reports_no_rotation(
    slack_command_harness: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unconfigured rotation handle is reported and no modal opens."""
    monkeypatch.setattr(oncall_providers, "build_oncall_lookup", lambda services, settings=None: FakeUserRotationsService(None))

    slack_command_harness.dispatch("sre", "rotations view nobody")

    assert only_response(slack_command_harness)["text"] == "No user rotation configured for `nobody`."
    assert slack_command_harness.client.calls_to("views_open") == []


# --- packages/access/sync ---------------------------------------------------


@pytest.fixture
def fake_enqueue_user_sync(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    """Replace the access-sync ingress and its stores with recording fakes."""
    recorder = Recorder()
    monkeypatch.setattr(access_sync_slack, "enqueue_user_sync", recorder)
    for provider_name in (
        "get_access_sync_coordinator",
        "get_access_sync_job_status_store",
        "get_access_sync_lock_store",
        "get_access_sync_settings",
    ):
        monkeypatch.setattr(access_sync_slack, provider_name, lambda: object())
    return recorder


def _enqueued_job(*, already_running: bool) -> EnqueuedJob:
    return EnqueuedJob(
        job_id="job-42",
        platform="aws",
        user_email="ada@example.com",
        dry_run=False,
        started_at="2026-09-28T12:00:00Z",
        already_running=already_running,
    )


def test_access_sync_user_enqueues_one_job_and_returns_its_id(
    slack_command_harness: SlackCommandHarness, fake_enqueue_user_sync: Recorder
) -> None:
    """/sre access sync user enqueues exactly one normalised job and reports its id."""
    fake_enqueue_user_sync.returns = OperationResult.success(data=_enqueued_job(already_running=False))

    response = slack_command_harness.dispatch("sre", "access sync user Ada@Example.com AWS")

    assert response.status == 200
    assert len(fake_enqueue_user_sync.calls) == 1
    call = fake_enqueue_user_sync.calls[0]
    assert (call["user_email"], call["platform"], call["dry_run"]) == ("ada@example.com", "aws", False)
    text = only_response(slack_command_harness)["text"]
    assert "User sync enqueued for *ada@example.com* on *aws*" in text
    assert "`/sre access sync status job-42`" in text


def test_access_sync_user_already_running_points_at_the_existing_job(
    slack_command_harness: SlackCommandHarness, fake_enqueue_user_sync: Recorder
) -> None:
    """A sync already in flight is reported with the running job's id."""
    fake_enqueue_user_sync.returns = OperationResult.success(data=_enqueued_job(already_running=True))

    slack_command_harness.dispatch("sre", "access sync user ada@example.com aws")

    text = only_response(slack_command_harness)["text"]
    assert "User sync already in progress for *ada@example.com* on *aws*" in text
    assert "Job ID: `job-42`" in text


def test_access_sync_user_enqueue_failure_is_reported(
    slack_command_harness: SlackCommandHarness, fake_enqueue_user_sync: Recorder
) -> None:
    """An ingress failure becomes an ephemeral error carrying its message."""
    fake_enqueue_user_sync.returns = OperationResult.error(OperationStatus.TRANSIENT_ERROR, "lock store unavailable")

    slack_command_harness.dispatch("sre", "access sync user ada@example.com aws")

    reply = only_response(slack_command_harness)
    assert reply["response_type"] == "ephemeral"
    assert "lock store unavailable" in reply["text"]


# --- features/incident/postmortem ---------------------------------------------

CHANNEL_HISTORY = {
    "ok": True,
    "messages": [{"type": "message", "user": "U0RESPONDER", "text": "Rolled back the deploy", "ts": "1790000000.000100"}],
}


@pytest.fixture
def incident_channel(slack_command_harness: SlackCommandHarness) -> SlackCommandHarness:
    """An incident channel with history and a known responder; its incident record links the report doc-source."""
    slack_command_harness.client.replies.update(
        {
            "conversations_info": {"ok": True, "channel": {"created": 1789990000}},
            "conversations_history": CHANNEL_HISTORY,
            "users_info": {"ok": True, "user": {"profile": {"display_name": "Grace"}}},
        }
    )
    return slack_command_harness


def test_incident_draft_drafts_from_the_records_report(
    incident_channel: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/sre incident draft drafts once from the channel transcript and links the new document."""
    drafter = AsyncRecorder(
        OperationResult.success(
            data=DraftedDocument(document_id="doc-draft", created=True, drafted_headings=("Summary",), unanswered_headings=())
        )
    )
    monkeypatch.setattr(incident_report_service, "draft_incident_document", drafter)

    response = incident_channel.dispatch("sre", "incident draft")

    assert response.status == 200
    assert len(drafter.calls) == 1
    report, transcript = drafter.calls[0]["args"]
    assert report.vendor_id == "doc-source"
    assert [message.text for message in transcript] == ["Rolled back the deploy"]
    reply = only_response(incident_channel)
    assert reply["response_type"] == "ephemeral"
    assert "https://docs.google.com/document/d/doc-draft/edit" in reply["text"]


def test_incident_draft_without_a_report_on_the_record_does_not_draft(
    incident_channel: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the channel's incident has no report the command explains as before and never calls the drafter."""
    seed_legacy_incident(incident_channel.records, CHANNEL_ID)
    drafter = AsyncRecorder()
    monkeypatch.setattr(incident_report_service, "draft_incident_document", drafter)

    incident_channel.dispatch("sre", "incident draft")

    assert only_response(incident_channel)["text"] == "I couldn't find an incident document bookmarked in this channel."
    assert drafter.calls == []


# --- features/incident/response ----------------------------------------------


@pytest.fixture
def response_catalogues() -> Iterator[None]:
    """The response catalogues, loaded as the lifespan does at startup, then an empty service again."""
    load_plugin_catalogues(incident_response_plugin.register_i18n_resources)
    yield
    reset_translation_service()


@pytest.mark.usefixtures("response_catalogues")
def test_incident_summarize_returns_the_summary_ephemerally(
    incident_channel: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/sre incident summarize summarises the channel transcript once."""
    writer = InMemoryAIWriter(respond=lambda source, instructions: "The deploy was rolled back.")
    monkeypatch.setattr(incident_response_providers, "ai_writer", lambda: writer)

    response = incident_channel.dispatch("sre", "incident summarize")

    assert response.status == 200
    assert len(writer.calls) == 1
    assert writer.calls[0].source.endswith("Grace: Rolled back the deploy")
    reply = only_response(incident_channel)
    assert reply["response_type"] == "ephemeral"
    assert reply["text"].startswith("🧾 AI-generated Incident summary\n\n")
    assert "The deploy was rolled back." in reply["text"]


@pytest.mark.usefixtures("response_catalogues")
def test_incident_summarize_with_empty_history_says_there_is_nothing_yet(
    incident_channel: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A channel without messages is answered with a notice, not an error."""
    incident_channel.client.replies["conversations_history"] = {"ok": True, "messages": []}
    monkeypatch.setattr(incident_response_providers, "ai_writer", InMemoryAIWriter)

    incident_channel.dispatch("sre", "incident summarize")

    assert only_response(incident_channel)["text"] == "There's nothing to summarize yet in this channel."


@pytest.mark.usefixtures("response_catalogues")
def test_incident_summarize_outside_an_incident_channel_is_refused_and_reads_no_history(
    incident_channel: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another channel gets the refusal privately; Slack is asked for none of its messages and no model is called."""
    writer = InMemoryAIWriter()
    monkeypatch.setattr(incident_response_providers, "ai_writer", lambda: writer)

    incident_channel.dispatch("sre", "incident summarize", channel_id="C0OTHER")

    reply = only_response(incident_channel)
    assert reply["response_type"] == "ephemeral"
    assert reply["text"] == "This channel is not an incident channel, so there is nothing to summarize."
    assert "conversations_history" not in [name for name, _ in incident_channel.client.calls]
    assert writer.calls == []


# --- packages/geolocate -----------------------------------------------------


def test_geolocate_posts_location_blocks_in_channel(
    slack_command_harness: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/sre geolocate <ip> looks the address up once and posts blocks to the channel."""
    lookup = Recorder(
        OperationResult.success(
            data={
                "city": "Mountain View",
                "country": "United States",
                "country_code": "US",
                "latitude": 37.386,
                "longitude": -122.0838,
            }
        )
    )
    monkeypatch.setattr(geolocate_slack, "geolocate_ip", lookup)

    response = slack_command_harness.dispatch("sre", "geolocate 8.8.8.8")

    assert response.status == 200
    assert [call["ip_address"] for call in lookup.calls] == ["8.8.8.8"]
    reply = only_response(slack_command_harness)
    assert reply["response_type"] == "in_channel"
    assert "Mountain View" in str(reply["blocks"])


def test_geolocate_unknown_address_reports_not_found(
    slack_command_harness: SlackCommandHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A NOT_FOUND lookup is reported ephemerally with the queried address."""
    monkeypatch.setattr(geolocate_slack, "geolocate_ip", Recorder(OperationResult.error(OperationStatus.NOT_FOUND, "not found")))

    slack_command_harness.dispatch("sre", "geolocate 10.0.0.1")

    assert only_response(slack_command_harness) == {
        "url": RESPONSE_URL,
        "text": "❌ Location not found for IP: 10.0.0.1",
        "response_type": "ephemeral",
    }
