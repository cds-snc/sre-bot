"""``declare``: the record first, then the conversation and its binding, then the resources, invites and list row.

Runs over the core in-memory fakes (incident store, conversation, report, video call,
list projection and placement schedule lookup, each held to its adapter by a core
suite), the on-call capability's in-memory lookup, real claims (``ThreadedClaims``
over the in-memory conditional-write store) and test-local texts that render each
message from its inputs, with a test-local card renderer that names the title,
severity and source alert it shows (the card's own projector, ``CardProjector``, over
the same fakes). A test-local subclass fails one port where a test needs it.
Assertions read the fakes back in domain terms: the stored record and its
references, the channel's card, thread reply, bookmarks and invites, the list rows and
the stage outcomes the service returns, since the cutover's entry points render their
replies from those.

Rules under test (decisions/incident-management.md, oncall.md; TASK-145.7.9 plan):
the record is the commit point, written first under the id derived from the
idempotency key, and never rolled back; right after the conversation and its binding
come the announcement and one invite of the declarer and the configured groups, before
the on-call lookup, the report and the video call (an ordering recorder wraps the fakes
in one shared log); the on-call people not invited already are invited in a second call; a failed conversation leaves an open
incident with no surface and still writes the list row; each later failure leaves
its reference empty and the declare continues; a rerun with the same key is the
retry: it fills only what is missing and posts nothing twice; one run per incident
at a time; the declarer, on-call people and the configured groups are invited once
each, a group only when its id is configured; a failing on-call source invites
nobody and says so under the card; the initial status comes from the policy; the caller's progress
is told once the declarer is invited, and never when there is no conversation (a
recording progress reads the conversation's invites at the moment it is told). In the
later phase the on-call lookup, the report copy, the video call create and the
channel's set-up run at the same time while the record is written one reference at a
time: gated fakes (each waits on an ``asyncio.Event`` the other sets, bounded by a
timeout) only finish when both calls run at once, and a test-local store refuses a
reference write that starts while another is running, as a versioned store refuses a
stale one. The channel's bookmarks, card and its first reply keep one order whichever
call finishes first; an exception in one call is raised only once every other call
finished, each created reference is stored, the stored report is filled and the card
is posted, so a
retry, which skips what the record already names, leaves nothing undone. The run logs
its duration and each step's duration in seconds
(decisions/observability.md; the later phase's steps overlap), and how long after its
start the announcement was posted, so a slow step shows in production logs.
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.oncall.adapters.in_memory import InMemoryOnCallLookup
from capabilities.oncall.api import (
    OPSGENIE,
    ROTATIONS,
    Account,
    OnCallPerson,
    Rotation,
    Schedule,
    SchedulePurpose,
    ScheduleReference,
)
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentStatus, Severity
from features.incident.core.adapters.in_memory import (
    InMemoryIncidentConversation,
    InMemoryIncidentListProjection,
    InMemoryIncidentReport,
    InMemoryIncidentStore,
    InMemoryPlacementScheduleLookup,
    InMemoryVideoCall,
)
from features.incident.core.api import (
    ConversationName,
    ConversationReference,
    Incident,
    MessageReference,
    ReferenceKind,
    ReportPlacement,
    ReportReference,
    VideoCallReference,
)
from features.incident.response.adapters.claims import ThreadedClaims
from features.incident.response.service.card import CardProjector, IncidentCard, RenderedCard
from features.incident.response.service.conversation import name_claim_key
from features.incident.response.service.declare import (
    ChatSurface,
    Declared,
    DeclarePolicy,
    DeclarePorts,
    DeclareProgress,
    DeclareRequest,
    declare,
    declare_claim_key,
    incident_id_for,
)
from features.incident.response.service.status import StageOutcome
from features.incident.response.settings import SecurityIncidentConversation
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from tests.factories.incident import GOOGLE_TENANT, SLACK_TENANT

pytestmark = pytest.mark.unit

AT = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)
DECLARER = "U0DECLARER"
KEY = "slack:T0SLACK:V0VIEW"
PLACEMENT = ReportPlacement(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="F0PAYMENTS", label="Payments")
NOTIFY = ReportPlacement(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="F0NOTIFY", label="Notify")
WEBSITE = ReportPlacement(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="F0WEBSITE", label="Website")
SCHEDULE = ScheduleReference(system=OPSGENIE, id="sched-payments")
NOTIFY_SCHEDULE = ScheduleReference(system=OPSGENIE, id="sched-notify")
WEBSITE_ROTATION = ScheduleReference(system=ROTATIONS, id="cl-atc-website")
ROTATION_PERSON = OnCallPerson(email=None, account=Account(platform="slack", tenant=SLACK_TENANT, account_id="U0ATC"))
ANNOUNCEMENTS = "C0ANNOUNCE"
ALERT = MessageReference(
    system=WorkplaceSystem.SLACK,
    tenant=SLACK_TENANT,
    conversation_id="C0ALERTS",
    message_id="1700000000.000100",
    url="https://slack.example/archives/C0ALERTS/p1700000000000100",
)
GROUPS = {
    "S0SEC": ["U0SEC1", DECLARER],
    "S0ADMIN": ["U0ADMIN", "U0SEC1"],
    "S0POLICY": ["U0POL1", "U0SEC1"],
    "S0NOTIFY": ["U0NOTIFY"],
}
ACCOUNTS = {"oncall@example.org": "U0ONCALL"}
POLICY = DeclarePolicy(
    initial_status=IncidentStatus.OPEN,
    production=True,
    announcement_channel_id=ANNOUNCEMENTS,
    security_group_id="S0SEC",
    admin_group_id="",
    security_incident_conversation=SecurityIncidentConversation.PUBLIC,
    policy_group_id="S0POLICY",
    notify_management_group_id="S0NOTIFY",
    notify_management_placement_id="F0NOTIFY",
    conversation_name_attempts=5,
)


class ChannelLanguages:
    """English only everywhere but the announcement channel, which is written in French then English."""

    def shared_languages(self, *, system: WorkplaceSystem, tenant: str, conversation_id: str) -> tuple[str, ...]:
        return ("fr-FR", "en-US") if conversation_id == ANNOUNCEMENTS else ("en-US",)

    def reply_languages(self, user_locale: str | None) -> tuple[str, ...]:
        return ("en-US",)


LANGUAGES = ChannelLanguages()


def _in(languages: tuple[str, ...]) -> str:
    """Nothing for the incident channel's English; the languages otherwise, so a test sees which ones a post got."""
    return "" if languages == ("en-US",) else f" [{', '.join(languages)}]"


class Texts:
    """Renders each message from its inputs, so a test can tell which incident and reference it names."""

    def topic(self, incident: Incident) -> str:
        return f"topic {incident.title}"

    def purpose(self, incident: Incident) -> str:
        return f"purpose {incident.title}"

    def canvas(self, incident: Incident) -> str:
        return f"# canvas {incident.title}"

    def announcement(self, incident: Incident, conversation: ConversationReference, languages: tuple[str, ...]) -> str:
        return f"announce {incident.id} in {conversation.vendor_id}{_in(languages)}"

    def private_announcement(self, incident: Incident, languages: tuple[str, ...]) -> str:
        return f"a security incident, ask {incident.declared_by}{_in(languages)}"

    def report_bookmark(self) -> str:
        return "Report"

    def report_placeholders(
        self, incident: Incident, conversation: ConversationReference | None, on_call: tuple[OnCallPerson, ...]
    ) -> dict[str, str]:
        channel = conversation.vendor_id if conversation is not None else ""
        return {"{{name}}": incident.title, "{{slack-channel}}": channel, "{{on-call}}": str(len(on_call))}

    def video_call_bookmark(self) -> str:
        return "Meet"

    def source_alert_bookmark(self) -> str:
        return "Alert"

    def on_call_unavailable(self, incident: Incident, languages: tuple[str, ...]) -> str:
        return f"nobody on call invited{_in(languages)}"


class Renderer:
    """Names the card's title, then its severity and source alert when set, so a test sees what the card shows."""

    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        severity = f" severity {card.severity.name}" if card.severity is not None else ""
        alert = f" alert {card.source_alert.message_id}" if card.source_alert is not None else ""
        text = f"card {card.title}{severity}{alert}"
        return RenderedCard(text=text, blocks=({"type": "section", "text": {"type": "mrkdwn", "text": text}},))


@dataclass
class World:
    """The ports over fakes, each kept for assertions."""

    incidents: InMemoryIncidentStore
    conversations: InMemoryIncidentConversation
    reports: InMemoryIncidentReport
    video_calls: InMemoryVideoCall
    projection: InMemoryIncidentListProjection
    claims: ThreadedClaims
    schedules: InMemoryPlacementScheduleLookup
    oncall: InMemoryOnCallLookup

    def ports(self, *, chat: bool = True) -> DeclarePorts:
        return DeclarePorts(
            incidents=self.incidents,
            reports=self.reports,
            video_calls=self.video_calls,
            projection=self.projection,
            claims=self.claims,
            schedules=self.schedules,
            oncall=self.oncall,
            chat=ChatSurface(self.conversations, tenant=SLACK_TENANT, languages=LANGUAGES, cards=self.cards()) if chat else None,
        )

    def cards(self) -> CardProjector:
        return CardProjector(
            incidents=self.incidents,
            conversations=self.conversations,
            claims=self.claims,
            renderer=Renderer(),
            languages=LANGUAGES,
            lookup_messages=50,
            refresh_attempts=3,
        )


def _world(
    *,
    conversations: InMemoryIncidentConversation | None = None,
    video_calls: InMemoryVideoCall | None = None,
    projection: InMemoryIncidentListProjection | None = None,
    oncall: InMemoryOnCallLookup | None = None,
) -> World:
    return World(
        incidents=InMemoryIncidentStore(),
        conversations=conversations
        if conversations is not None
        else InMemoryIncidentConversation(
            tenant=SLACK_TENANT, open_ids=[ANNOUNCEMENTS, "C0ALERTS"], groups=GROUPS, accounts=ACCOUNTS
        ),
        reports=InMemoryIncidentReport(next_ids=["D0REPORT"]),
        video_calls=video_calls if video_calls is not None else InMemoryVideoCall(),
        projection=projection if projection is not None else InMemoryIncidentListProjection(),
        claims=ThreadedClaims(InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)),
        schedules=InMemoryPlacementScheduleLookup(
            {"F0PAYMENTS": SCHEDULE, "F0NOTIFY": NOTIFY_SCHEDULE, "F0WEBSITE": WEBSITE_ROTATION}
        ),
        oncall=oncall
        if oncall is not None
        else InMemoryOnCallLookup(
            people={
                SCHEDULE: (
                    OnCallPerson(email="oncall@example.org", account=None),
                    OnCallPerson(email=None, account=Account(platform="slack", tenant=SLACK_TENANT, account_id="U0ROT")),
                ),
                NOTIFY_SCHEDULE: (),
            }
        ),
    )


def _request(**changes: object) -> DeclareRequest:
    request = DeclareRequest(
        idempotency_key=KEY,
        title="Payments down",
        security_incident=False,
        declarer=DECLARER,
        declared_at=AT,
        placement=PLACEMENT,
    )
    return replace(request, **changes)  # type: ignore[arg-type]


async def _declare(
    world: World,
    request: DeclareRequest | None = None,
    *,
    policy: DeclarePolicy = POLICY,
    chat: bool = True,
    progress: DeclareProgress | None = None,
) -> Declared:
    result = await declare(request or _request(), world.ports(chat=chat), policy, Texts(), progress)
    assert result.is_success, result.message
    assert result.data is not None
    return result.data


def _channel(declared: Declared) -> ConversationReference:
    assert declared.incident.conversation is not None
    return declared.incident.conversation


async def test_full_success_writes_the_record_and_every_reference_under_the_keys_id() -> None:
    world = _world()

    declared = await _declare(world)

    stored = (await world.incidents.get(incident_id_for(KEY))).data
    assert stored == declared.incident
    assert stored is not None
    assert stored.status is IncidentStatus.OPEN
    assert stored.declared_by == DECLARER
    assert stored.conversation == ConversationReference(system=WorkplaceSystem.SLACK, tenant=SLACK_TENANT, vendor_id="C0NEW1")
    assert stored.report is not None and stored.report.vendor_id == "D0REPORT"
    assert stored.video_call is not None and stored.video_call.vendor_id == "spaces/call-1"
    assert declared.created
    assert [stage.outcome for stage in (declared.conversation, declared.report, declared.video_call, declared.list_row)] == [
        StageOutcome.DONE
    ] * 4


async def test_the_conversation_is_named_set_up_bookmarked_and_announced() -> None:
    world = _world()

    declared = await _declare(world)

    channel = _channel(declared)
    assert world.conversations.topic_of(channel) == "topic Payments down"
    assert world.conversations.purpose_of(channel) == "purpose Payments down"
    assert world.conversations.canvas_of(channel) == "# canvas Payments down"
    assert world.conversations.bookmarks_of(channel) == (
        ("Report", "https://docs.google.com/document/d/D0REPORT/edit"),
        ("Meet", "https://meet.google.com/call-1"),
    )
    assert world.conversations.posts_in(channel) == ("card Payments down",)
    announcements = ConversationReference(system=WorkplaceSystem.SLACK, tenant=SLACK_TENANT, vendor_id=ANNOUNCEMENTS)
    assert world.conversations.posts_in(announcements) == (f"announce {declared.incident.id} in C0NEW1 [fr-FR, en-US]",)


async def test_the_report_is_filed_in_the_placement_with_its_placeholders() -> None:
    world = _world()

    declared = await _declare(world)

    report = declared.incident.report
    assert report is not None
    assert world.reports.filed_in(report) == "F0PAYMENTS"
    assert world.reports.placeholders_of(report) == {
        "{{name}}": "Payments down",
        "{{slack-channel}}": "C0NEW1",
        "{{on-call}}": "2",
    }


async def test_the_declarer_is_the_incident_commander() -> None:
    world = _world()

    declared = await _declare(world)

    stored = (await world.incidents.get(incident_id_for(KEY))).data
    assert stored is not None
    assert stored.incident_commander == DECLARER == declared.incident.incident_commander


async def test_the_initial_status_comes_from_the_policy() -> None:
    world = _world()

    declared = await _declare(world, policy=replace(POLICY, initial_status=IncidentStatus.IN_PROGRESS))

    assert declared.incident.status is IncidentStatus.IN_PROGRESS
    assert world.projection.rows[0][3] == "In Progress"


async def test_the_declarer_and_the_on_call_people_are_invited_once() -> None:
    world = _world()

    declared = await _declare(world)

    assert world.conversations.invited_to(_channel(declared)) == (DECLARER, "U0ROT", "U0ONCALL")
    assert declared.on_call.outcome is StageOutcome.DONE


async def test_a_security_incident_with_policy_help_invites_both_groups_without_duplicates() -> None:
    world = _world()

    declared = await _declare(world, _request(security_incident=True, policy_help=True))

    assert world.conversations.invited_to(_channel(declared)) == (DECLARER, "U0SEC1", "U0POL1", "U0ROT", "U0ONCALL")


async def test_a_group_whose_id_is_not_configured_is_not_invited() -> None:
    world = _world()
    unconfigured = replace(POLICY, security_group_id="", policy_group_id="")

    declared = await _declare(world, _request(security_incident=True, policy_help=True), policy=unconfigured)

    assert world.conversations.invited_to(_channel(declared)) == (DECLARER, "U0ROT", "U0ONCALL")
    assert declared.invites.outcome is StageOutcome.DONE


async def test_the_notify_placement_invites_the_notify_management_group() -> None:
    world = _world()

    declared = await _declare(world, _request(placement=NOTIFY))

    assert world.conversations.invited_to(_channel(declared)) == (DECLARER, "U0NOTIFY")


@pytest.mark.parametrize(
    "oncall",
    [
        pytest.param(InMemoryOnCallLookup(), id="source-fails"),
        pytest.param(None, id="no-placement"),
    ],
)
async def test_without_an_on_call_answer_nobody_on_call_is_invited_and_the_channel_says_so(
    oncall: InMemoryOnCallLookup | None,
) -> None:
    world = _world(oncall=oncall)
    request = _request() if oncall is not None else _request(placement=None)

    declared = await _declare(world, request)

    channel = _channel(declared)
    assert world.conversations.invited_to(channel) == (DECLARER,)
    assert "nobody on call invited" in world.conversations.posts_in(channel)
    assert declared.on_call.outcome is not StageOutcome.DONE


class CountingOnCall(InMemoryOnCallLookup):
    """The in-memory lookup, recording each reference ``on_call_now`` is asked for."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.asked: list[ScheduleReference] = []

    async def on_call_now(
        self, reference: ScheduleReference, *, rotation: str | None = None
    ) -> OperationResult[tuple[OnCallPerson, ...]]:
        self.asked.append(reference)
        return await super().on_call_now(reference, rotation=rotation)


def _website_rotation(purpose: SchedulePurpose | None) -> CountingOnCall:
    """The website rotation with its week's person; ``None`` leaves its schedule unseeded, so its purpose is not found."""
    rotation = Rotation("CanadaLogin Website ATC", (ROTATION_PERSON,), 1, AT)
    schedules = {} if purpose is None else {WEBSITE_ROTATION: Schedule(WEBSITE_ROTATION, "ATC", (rotation,), (), purpose=purpose)}
    return CountingOnCall(people={WEBSITE_ROTATION: (ROTATION_PERSON,)}, schedules=schedules)


@pytest.mark.parametrize(
    ("purpose", "reason"),
    [
        pytest.param(SchedulePurpose.POINT_OF_CONTACT, "not_on_call_purpose", id="point-of-contact"),
        pytest.param(None, None, id="purpose-unknown"),
    ],
)
async def test_a_schedule_not_answered_as_on_call_invites_nobody_from_it_and_the_declare_completes(
    purpose: SchedulePurpose | None, reason: str | None
) -> None:
    oncall = _website_rotation(purpose)
    world = _world(oncall=oncall)

    with capture_logs() as events:
        declared = await _declare(world, _request(placement=WEBSITE))

    channel = _channel(declared)
    assert world.conversations.invited_to(channel) == (DECLARER,)
    assert "nobody on call invited" in world.conversations.posts_in(channel)
    assert oncall.asked == []
    assert declared.on_call.outcome is not StageOutcome.DONE
    assert declared.on_call.reason == reason
    assert declared.messages.outcome is StageOutcome.DONE
    if purpose is not None:
        skipped = [event for event in events if event["event"] == "incident_declare_on_call_skipped"]
        assert [(event["schedule_id"], event["purpose"]) for event in skipped] == [("cl-atc-website", "point_of_contact")]


async def test_a_rotation_answered_as_on_call_invites_its_person() -> None:
    oncall = _website_rotation(SchedulePurpose.ON_CALL)
    world = _world(oncall=oncall)

    declared = await _declare(world, _request(placement=WEBSITE))

    assert world.conversations.invited_to(_channel(declared)) == (DECLARER, "U0ATC")
    assert oncall.asked == [WEBSITE_ROTATION]
    assert declared.on_call.outcome is StageOutcome.DONE


async def test_a_severity_and_a_source_alert_are_on_the_card_and_the_alert_bookmarked() -> None:
    world = _world()

    declared = await _declare(world, _request(severity=Severity.SEV2, source_alert=ALERT))

    channel = _channel(declared)
    assert world.conversations.posts_in(channel) == (f"card Payments down severity SEV2 alert {ALERT.message_id}",)
    assert ("Alert", ALERT.url) in world.conversations.bookmarks_of(channel)
    assert declared.incident.source_alert == ALERT


class OrderedConversation(InMemoryIncidentConversation):
    """Logs each post's conversation and each invite's accounts to the shared log, then behaves as the fake."""

    def __init__(self, log: list[tuple[str, object]], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._log = log

    async def post(self, conversation: ConversationReference, text: Any, *args: Any, **kwargs: Any) -> Any:
        self._log.append(("post", conversation.vendor_id))
        return await super().post(conversation, text, *args, **kwargs)

    async def invite(self, conversation: ConversationReference, account_ids: Sequence[str]) -> OperationResult[None]:
        self._log.append(("invite", tuple(account_ids)))
        return await super().invite(conversation, account_ids)


class OrderedSchedules(InMemoryPlacementScheduleLookup):
    def __init__(self, log: list[tuple[str, object]], schedules: dict[str, ScheduleReference]) -> None:
        super().__init__(schedules)
        self._log = log

    async def schedule_for(self, placement: ReportPlacement) -> OperationResult[ScheduleReference | None]:
        self._log.append(("schedule", placement.vendor_id))
        return await super().schedule_for(placement)


class OrderedReports(InMemoryIncidentReport):
    def __init__(self, log: list[tuple[str, object]], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._log = log

    async def create_from_template(
        self, title: str, placement: ReportPlacement | None = None
    ) -> OperationResult[ReportReference]:
        self._log.append(("report", title))
        return await super().create_from_template(title, placement)


class OrderedVideoCalls(InMemoryVideoCall):
    def __init__(self, log: list[tuple[str, object]]) -> None:
        super().__init__()
        self._log = log

    async def create(self) -> OperationResult[VideoCallReference]:
        self._log.append(("video_call", None))
        return await super().create()


class LoggedProgress:
    def __init__(self, log: list[tuple[str, object]]) -> None:
        self._log = log

    async def joined(self, incident: Incident) -> None:
        self._log.append(("joined", incident.id))


def _ordered_world(log: list[tuple[str, object]], groups: dict[str, list[str]] = GROUPS) -> World:
    world = _world(
        conversations=OrderedConversation(
            log, tenant=SLACK_TENANT, open_ids=[ANNOUNCEMENTS, "C0ALERTS"], groups=groups, accounts=ACCOUNTS
        )
    )
    world.schedules = OrderedSchedules(log, {"F0PAYMENTS": SCHEDULE, "F0NOTIFY": NOTIFY_SCHEDULE})
    world.reports = OrderedReports(log, next_ids=["D0REPORT"])
    world.video_calls = OrderedVideoCalls(log)
    return world


async def test_the_announcement_and_the_declarer_and_groups_invite_come_before_the_on_call_lookup_report_and_video_call() -> None:
    log: list[tuple[str, object]] = []
    world = _ordered_world(log)

    declared = await _declare(world, _request(security_incident=True), progress=LoggedProgress(log))

    assert log[:4] == [
        ("post", ANNOUNCEMENTS),
        ("invite", (DECLARER, "U0SEC1")),
        ("joined", declared.incident.id),
        ("schedule", "F0PAYMENTS"),
    ]
    assert log.index(("report", "Payments down")) < log.index(("video_call", None))
    assert ("invite", ("U0ROT", "U0ONCALL")) in log[4:]
    assert declared.invites.outcome is StageOutcome.DONE


async def test_an_on_call_person_invited_early_through_a_group_is_not_invited_again() -> None:
    log: list[tuple[str, object]] = []
    world = _ordered_world(log, groups={**GROUPS, "S0SEC": ["U0SEC1", "U0ROT"]})

    declared = await _declare(world, _request(security_incident=True))

    assert [entry for entry in log if entry[0] == "invite"] == [
        ("invite", (DECLARER, "U0SEC1", "U0ROT")),
        ("invite", ("U0ONCALL",)),
    ]
    assert declared.invites.outcome is StageOutcome.DONE


class FirstInviteFails(OrderedConversation):
    """The first invite fails transiently; later invites behave as the fake."""

    async def invite(self, conversation: ConversationReference, account_ids: Sequence[str]) -> OperationResult[None]:
        if not any(entry[0] == "invite" for entry in self._log):
            self._log.append(("invite", tuple(account_ids)))
            return OperationResult.transient_error("Slack invite timed out")
        return await super().invite(conversation, account_ids)


async def test_an_early_invite_that_failed_leaves_the_on_call_people_to_the_second_invite() -> None:
    log: list[tuple[str, object]] = []
    world = _ordered_world(log)
    world.conversations = FirstInviteFails(
        log, tenant=SLACK_TENANT, open_ids=[ANNOUNCEMENTS], groups={**GROUPS, "S0SEC": ["U0ROT"]}, accounts=ACCOUNTS
    )

    declared = await _declare(world, _request(security_incident=True), progress=LoggedProgress(log))

    assert [entry for entry in log if entry[0] == "invite"] == [
        ("invite", (DECLARER, "U0ROT")),
        ("invite", ("U0ROT", "U0ONCALL")),
    ]
    assert not any(entry[0] == "joined" for entry in log)
    assert declared.invites.outcome is StageOutcome.FAILED


async def test_a_failed_channel_create_writes_the_record_and_posts_nothing() -> None:
    log: list[tuple[str, object]] = []
    world = _ordered_world(log)
    world.conversations = NoCreate(tenant=SLACK_TENANT, open_ids=[ANNOUNCEMENTS], groups=GROUPS)

    declared = await _declare(world)

    assert (await world.incidents.get(declared.incident.id)).data is not None
    announcements = ConversationReference(system=WorkplaceSystem.SLACK, tenant=SLACK_TENANT, vendor_id=ANNOUNCEMENTS)
    assert world.conversations.posts_in(announcements) == ()
    assert declared.invites.reason == "no_conversation"


class RecordingProgress:
    """Records each incident it is told about, with who its conversation had invited by then."""

    def __init__(self, conversations: InMemoryIncidentConversation) -> None:
        self._conversations = conversations
        self.told: list[tuple[Incident, tuple[str, ...]]] = []

    async def joined(self, incident: Incident) -> None:
        invited = () if incident.conversation is None else tuple(self._conversations.invited_to(incident.conversation))
        self.told.append((incident, invited))


async def test_the_progress_is_told_once_with_the_conversation_after_the_declarer_is_invited() -> None:
    world = _world()
    progress = RecordingProgress(world.conversations)

    declared = await _declare(world, progress=progress)

    [(incident, invited)] = progress.told
    assert incident.id == declared.incident.id
    assert incident.conversation == _channel(declared)
    assert DECLARER in invited


class NoCreate(InMemoryIncidentConversation):
    """Every conversation create fails transiently with nothing created."""

    async def create(self, name: ConversationName, *, private: bool) -> OperationResult[ConversationReference]:
        return OperationResult.transient_error("Slack create timed out")


async def test_the_policys_name_bound_limits_the_candidates_declare_tries() -> None:
    """With a bound of two and both names held by another incident, declare stops at two.

    Real claims hold attempts 1 and 2 for another incident, so each is skipped
    without a create; a third name would be free, so reaching it would create a
    conversation. The stage failing with CONVERSATION_NAME_TAKEN and no conversation
    created proves the policy's bound, not a default, reached the loop.
    """
    world = _world()
    for attempt in (1, 2):
        key = name_claim_key(SLACK_TENANT, ConversationName("Payments down", AT.date(), production=True, attempt=attempt))
        held = await world.claims.claim(key)
        assert held.claim_token is not None
        await world.claims.complete(key, {"incident_id": "inc-other"}, held.claim_token)

    declared = await _declare(world, policy=replace(POLICY, conversation_name_attempts=2))

    assert declared.conversation.outcome is StageOutcome.FAILED
    assert declared.conversation.error_code == ErrorCode.CONVERSATION_NAME_TAKEN
    assert declared.incident.conversation is None
    third = ConversationName("Payments down", AT.date(), production=True, attempt=3)
    assert (await world.conversations.find_own(third)).data is None


async def test_a_failing_conversation_leaves_an_open_incident_with_no_surface_and_writes_the_list_row() -> None:
    world = _world(conversations=NoCreate(tenant=SLACK_TENANT, open_ids=[ANNOUNCEMENTS], groups=GROUPS))

    declared = await _declare(world)

    stored = (await world.incidents.get(declared.incident.id)).data
    assert stored is not None and stored.status.is_open
    assert stored.conversation is None
    assert stored.report is not None
    assert declared.conversation.outcome is StageOutcome.FAILED
    assert declared.list_row.outcome is StageOutcome.DONE
    assert world.projection.rows[0][10] == declared.incident.id


class NoInvite(InMemoryIncidentConversation):
    """Every invite fails transiently; everything else behaves as the fake."""

    async def invite(self, conversation: ConversationReference, account_ids: Sequence[str]) -> OperationResult[None]:
        return OperationResult.transient_error("Slack invite timed out")


async def test_the_progress_is_not_told_when_the_declarers_invite_failed() -> None:
    world = _world(
        conversations=NoInvite(tenant=SLACK_TENANT, open_ids=[ANNOUNCEMENTS, "C0ALERTS"], groups=GROUPS, accounts=ACCOUNTS)
    )
    progress = RecordingProgress(world.conversations)

    declared = await _declare(world, progress=progress)

    assert declared.invites.outcome is StageOutcome.FAILED
    assert progress.told == []


async def test_a_group_that_cannot_be_read_still_tells_the_progress_once_the_declarer_is_invited() -> None:
    world = _world()
    progress = RecordingProgress(world.conversations)

    declared = await _declare(
        world, _request(security_incident=True), policy=replace(POLICY, security_group_id="S0MISSING"), progress=progress
    )

    assert declared.invites.outcome is StageOutcome.FAILED
    [(_, invited)] = progress.told
    assert DECLARER in invited


@pytest.mark.parametrize("chat", [True, False], ids=["channel_not_created", "no_chat_platform"])
async def test_the_progress_is_never_told_without_a_conversation(chat: bool) -> None:
    world = _world(conversations=NoCreate(tenant=SLACK_TENANT, open_ids=[ANNOUNCEMENTS], groups=GROUPS))
    progress = RecordingProgress(world.conversations)

    declared = await _declare(world, chat=chat, progress=progress)

    assert declared.incident.conversation is None
    assert progress.told == []


async def test_without_a_chat_platform_the_incident_is_declared_through_the_api_alone() -> None:
    world = _world()

    declared = await _declare(world, chat=False)

    assert declared.incident.conversation is None
    assert declared.incident.report is not None
    assert declared.conversation.reason == "no_chat_platform"
    assert len(world.projection.rows) == 1


async def test_a_failing_video_call_leaves_its_reference_empty_and_the_declare_continues() -> None:
    world = _world(video_calls=InMemoryVideoCall(fail_with=OperationResult.transient_error("Meet down")))

    declared = await _declare(world)

    assert declared.incident.video_call is None
    assert declared.video_call.outcome is StageOutcome.FAILED
    assert declared.incident.report is not None
    assert world.conversations.posts_in(_channel(declared)) == ("card Payments down",)


async def test_a_failing_list_row_is_reported_and_the_incident_stays_declared() -> None:
    world = _world(projection=InMemoryIncidentListProjection(fail_with=OperationResult.transient_error("Sheets down")))

    declared = await _declare(world)

    assert declared.list_row.outcome is StageOutcome.FAILED
    assert (await world.incidents.get(declared.incident.id)).data is not None


async def test_a_rerun_with_the_same_key_fills_what_is_missing_and_posts_nothing_twice() -> None:
    world = _world(video_calls=InMemoryVideoCall(fail_with=OperationResult.transient_error("Meet down")))
    first = await _declare(world)
    world.video_calls = InMemoryVideoCall()

    second = await _declare(world)

    channel = _channel(second)
    assert second.incident.id == first.incident.id
    assert not second.created
    assert second.incident.video_call is not None
    assert world.reports.filed_in(second.incident.report) == "F0PAYMENTS"  # type: ignore[arg-type]
    assert world.conversations.posts_in(channel) == ("card Payments down",)
    assert world.conversations.bookmarks_of(channel) == (
        ("Report", "https://docs.google.com/document/d/D0REPORT/edit"),
        ("Meet", "https://meet.google.com/call-1"),
    )
    announcements = ConversationReference(system=WorkplaceSystem.SLACK, tenant=SLACK_TENANT, vendor_id=ANNOUNCEMENTS)
    assert len(world.conversations.posts_in(announcements)) == 1
    assert len(world.projection.rows) == 1
    assert second.invites.outcome is StageOutcome.DONE
    assert world.conversations.invited_to(channel) == (DECLARER, "U0ROT", "U0ONCALL")


async def test_a_declare_already_running_for_the_key_is_refused_writing_nothing() -> None:
    world = _world()
    held = await world.claims.claim(declare_claim_key(incident_id_for(KEY)))
    assert held.claim_token is not None

    result = await declare(_request(), world.ports(), POLICY, Texts())

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert result.error_code == ErrorCode.DECLARE_IN_PROGRESS
    assert (await world.incidents.get(incident_id_for(KEY))).status is OperationStatus.NOT_FOUND


async def test_the_run_claim_is_released_so_a_later_retry_runs() -> None:
    world = _world()
    await _declare(world)

    held = await world.claims.claim(declare_claim_key(incident_id_for(KEY)))

    assert held.claim_token is not None


def test_the_id_is_derived_from_the_key_alone() -> None:
    assert incident_id_for(KEY) == incident_id_for(KEY)
    assert incident_id_for(KEY) != incident_id_for("slack:T0SLACK:V0OTHER")


async def test_the_conversation_is_named_for_the_declares_opening_day_in_production() -> None:
    world = _world()

    declared = await _declare(world, _request(declared_at=datetime(2026, 1, 2, 23, 0, tzinfo=UTC)))

    found = await world.conversations.find_own(ConversationName("Payments down", date(2026, 1, 2), production=True))
    assert found.data == _channel(declared)


_STEPS = ("record", "conversation", "on_call", "report", "video_call", "messages", "invites", "list_row")


class NoRecord(InMemoryIncidentStore):
    """Refuses every record write, as a store that is unavailable."""

    async def create(self, incident: Incident) -> OperationResult[Incident]:
        return OperationResult.transient_error("store unavailable")


def _event(events: Sequence[Mapping[str, object]], name: str) -> Mapping[str, object]:
    [event] = [event for event in events if event["event"] == name]
    return event


async def test_the_declared_event_carries_each_steps_duration_in_seconds_and_when_it_was_announced() -> None:
    world = _world()

    with capture_logs() as events:
        await _declare(world)

    declared = _event(events, "incident_declared")
    for step in _STEPS:
        duration = declared[f"{step}_duration_s"]
        assert isinstance(duration, float) and duration >= 0, step
    announced = declared["announced_after_s"]
    assert isinstance(announced, float)
    assert announced >= declared["record_duration_s"]  # type: ignore[operator]
    total = declared["duration_s"]
    assert isinstance(total, float) and total >= announced


async def test_without_an_announcement_channel_the_event_has_no_announcement_time() -> None:
    world = _world()

    with capture_logs() as events:
        await _declare(world, policy=replace(POLICY, announcement_channel_id=""))

    declared = _event(events, "incident_declared")
    assert "announced_after_s" not in declared
    assert isinstance(declared["messages_duration_s"], float)


async def test_a_refused_record_write_logs_how_long_the_write_took() -> None:
    world = replace(_world(), incidents=NoRecord())

    with capture_logs() as events:
        result = await declare(_request(), world.ports(), POLICY, Texts())

    assert result.status is OperationStatus.TRANSIENT_ERROR
    failed = _event(events, "incident_declare_record_failed")
    assert isinstance(failed["record_duration_s"], float) and failed["record_duration_s"] >= 0


GATE_TIMEOUT_S = 2.0


class Gates:
    """One event per call that has started; a gated fake waits for the other's, so it finishes only when both run at once."""

    def __init__(self) -> None:
        self.report = asyncio.Event()
        self.video_call = asyncio.Event()

    async def meet(self, started: asyncio.Event, other: asyncio.Event) -> None:
        started.set()
        await asyncio.wait_for(other.wait(), GATE_TIMEOUT_S)


class GatedReports(InMemoryIncidentReport):
    def __init__(self, gates: Gates, *, raises: bool = False, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._gates = gates
        self._raises = raises

    async def create_from_template(
        self, title: str, placement: ReportPlacement | None = None
    ) -> OperationResult[ReportReference]:
        await self._gates.meet(self._gates.report, self._gates.video_call)
        if self._raises:
            raise RuntimeError("Drive client bug")
        return await super().create_from_template(title, placement)


class GatedVideoCalls(InMemoryVideoCall):
    def __init__(self, gates: Gates, *, raises: bool = False) -> None:
        super().__init__()
        self._gates = gates
        self._raises = raises

    async def create(self) -> OperationResult[VideoCallReference]:
        await self._gates.meet(self._gates.video_call, self._gates.report)
        if self._raises:
            raise RuntimeError("Meet client bug")
        return await super().create()


class OneWriteAtATime(InMemoryIncidentStore):
    """Refuses a reference write that starts while another is running, as a versioned store refuses a stale write."""

    def __init__(self) -> None:
        super().__init__()
        self._writing = 0

    async def set_reference(self, incident_id: str, kind: ReferenceKind, reference: Any) -> OperationResult[Incident]:
        self._writing += 1
        try:
            await asyncio.sleep(0)
            if self._writing > 1:
                return OperationResult.error(
                    status=OperationStatus.PERMANENT_ERROR,
                    message="stale version",
                    error_code=ErrorCode.INCIDENT_RECORD_CONFLICT,
                )
            return await super().set_reference(incident_id, kind, reference)
        finally:
            self._writing -= 1


def _gated_world(gates: Gates, *, report_raises: bool = False, video_call_raises: bool = False) -> World:
    world = replace(_world(), incidents=OneWriteAtATime())
    world.reports = GatedReports(gates, raises=report_raises, next_ids=["D0REPORT"])
    world.video_calls = GatedVideoCalls(gates, raises=video_call_raises)
    return world


async def test_the_report_copy_and_the_video_call_create_run_at_once_and_both_references_are_stored() -> None:
    world = _gated_world(Gates())

    declared = await _declare(world)

    stored = (await world.incidents.get(declared.incident.id)).data
    assert stored is not None
    assert stored.report is not None and stored.report.vendor_id == "D0REPORT"
    assert stored.video_call is not None and stored.video_call.vendor_id == "spaces/call-1"
    assert declared.report.outcome is StageOutcome.DONE
    assert declared.video_call.outcome is StageOutcome.DONE
    assert world.reports.placeholders_of(stored.report)["{{on-call}}"] == "2"


class SlowReports(InMemoryIncidentReport):
    """Gives way to every other call several times before copying, so the report is the last call to finish."""

    async def create_from_template(
        self, title: str, placement: ReportPlacement | None = None
    ) -> OperationResult[ReportReference]:
        for _ in range(10):
            await asyncio.sleep(0)
        return await super().create_from_template(title, placement)


async def test_the_bookmarks_card_and_on_call_reply_keep_their_order_whichever_call_finishes_first() -> None:
    world = _world(oncall=InMemoryOnCallLookup())
    world.reports = SlowReports(next_ids=["D0REPORT"])

    declared = await _declare(world, _request(severity=Severity.SEV2, source_alert=ALERT))

    assert world.conversations.posts_in(_channel(declared)) == (
        f"card Payments down severity SEV2 alert {ALERT.message_id}",
        "nobody on call invited",
    )
    assert world.conversations.bookmarks_of(_channel(declared)) == (
        ("Report", "https://docs.google.com/document/d/D0REPORT/edit"),
        ("Meet", "https://meet.google.com/call-1"),
        ("Alert", ALERT.url),
    )


class NoReport(InMemoryIncidentReport):
    async def create_from_template(
        self, title: str, placement: ReportPlacement | None = None
    ) -> OperationResult[ReportReference]:
        return OperationResult.transient_error("Drive down")


async def test_a_failed_report_copy_still_stores_the_video_call() -> None:
    world = _world()
    world.reports = NoReport()

    declared = await _declare(world)

    assert declared.report.outcome is StageOutcome.FAILED
    assert declared.incident.report is None
    assert declared.video_call.outcome is StageOutcome.DONE
    stored = (await world.incidents.get(declared.incident.id)).data
    assert stored is not None and stored.video_call is not None
    assert world.conversations.posts_in(_channel(declared)) == ("card Payments down",)
    assert world.conversations.bookmarks_of(_channel(declared)) == (("Meet", "https://meet.google.com/call-1"),)


@pytest.mark.parametrize(
    ("report_raises", "video_call_raises"),
    [pytest.param(True, False, id="report_copy_raises"), pytest.param(False, True, id="video_call_create_raises")],
)
async def test_an_exception_in_one_call_is_raised_once_the_other_finished_and_its_reference_is_stored(
    report_raises: bool, video_call_raises: bool
) -> None:
    world = _gated_world(Gates(), report_raises=report_raises, video_call_raises=video_call_raises)

    with pytest.raises(RuntimeError):
        await declare(_request(), world.ports(), POLICY, Texts())

    stored = (await world.incidents.get(incident_id_for(KEY))).data
    assert stored is not None
    assert (stored.report is None) is report_raises
    assert (stored.video_call is None) is video_call_raises
    held = await world.claims.claim(declare_claim_key(incident_id_for(KEY)))
    assert held.claim_token is not None


class RaisingOnCall(InMemoryOnCallLookup):
    """An on-call source whose client raises, as an unexpected bug would."""

    async def on_call_now(
        self, reference: ScheduleReference, *, rotation: str | None = None
    ) -> OperationResult[tuple[OnCallPerson, ...]]:
        raise RuntimeError("on-call client bug")


async def test_a_raising_video_call_still_fills_the_stored_report_and_posts_the_card_before_raising() -> None:
    world = _gated_world(Gates(), video_call_raises=True)

    with pytest.raises(RuntimeError, match="Meet client bug"):
        await declare(_request(), world.ports(), POLICY, Texts())

    stored = (await world.incidents.get(incident_id_for(KEY))).data
    assert stored is not None and stored.report is not None and stored.conversation is not None
    assert world.reports.placeholders_of(stored.report)["{{on-call}}"] == "2"
    assert world.conversations.posts_in(stored.conversation) == ("card Payments down",)
    assert world.conversations.bookmarks_of(stored.conversation) == (
        ("Report", "https://docs.google.com/document/d/D0REPORT/edit"),
    )


async def test_a_raising_on_call_lookup_still_fills_the_report_and_posts_that_nobody_was_invited_before_raising() -> None:
    world = _world(oncall=RaisingOnCall())

    with pytest.raises(RuntimeError, match="on-call client bug"):
        await declare(_request(), world.ports(), POLICY, Texts())

    stored = (await world.incidents.get(incident_id_for(KEY))).data
    assert stored is not None and stored.report is not None and stored.conversation is not None
    assert world.reports.placeholders_of(stored.report)["{{on-call}}"] == "0"
    assert world.conversations.posts_in(stored.conversation) == ("card Payments down", "nobody on call invited")


async def test_a_retry_after_a_raise_leaves_the_report_filled_and_posts_nothing_twice() -> None:
    world = _gated_world(Gates(), video_call_raises=True)
    with pytest.raises(RuntimeError):
        await declare(_request(), world.ports(), POLICY, Texts())
    world.video_calls = InMemoryVideoCall()

    retried = await _declare(world)

    stored = (await world.incidents.get(retried.incident.id)).data
    assert stored is not None and stored.report is not None and stored.video_call is not None
    assert world.reports.placeholders_of(stored.report)["{{on-call}}"] == "2"
    assert world.conversations.posts_in(_channel(retried)) == ("card Payments down",)
    assert world.conversations.bookmarks_of(_channel(retried)) == (
        ("Report", "https://docs.google.com/document/d/D0REPORT/edit"),
        ("Meet", "https://meet.google.com/call-1"),
    )


PRIVATE = replace(POLICY, security_incident_conversation=SecurityIncidentConversation.PRIVATE)
ANNOUNCED_IN = ConversationReference(system=WorkplaceSystem.SLACK, tenant=SLACK_TENANT, vendor_id=ANNOUNCEMENTS)


@pytest.mark.parametrize(
    ("policy", "security_incident", "private"),
    [(PRIVATE, True, True), (PRIVATE, False, False), (POLICY, True, False)],
    ids=["security_incident", "other_incident", "public_by_configuration"],
)
async def test_only_a_security_incident_under_the_private_setting_gets_a_private_conversation(
    policy: DeclarePolicy, security_incident: bool, private: bool
) -> None:
    world = _world()

    declared = await _declare(world, _request(security_incident=security_incident), policy=policy)

    assert (await world.conversations.is_private(_channel(declared))).data is private


async def test_a_private_conversations_announcement_names_only_whom_to_ask() -> None:
    world = _world()

    await _declare(world, _request(security_incident=True), policy=PRIVATE)

    assert world.conversations.posts_in(ANNOUNCED_IN) == (f"a security incident, ask {DECLARER} [fr-FR, en-US]",)


@pytest.mark.parametrize("policy", [PRIVATE, POLICY], ids=["private", "public"])
async def test_a_security_incident_invites_the_declarer_the_security_and_admin_groups_and_who_is_on_call(
    policy: DeclarePolicy,
) -> None:
    world = _world()

    declared = await _declare(world, _request(security_incident=True), policy=replace(policy, admin_group_id="S0ADMIN"))

    assert world.conversations.invited_to(_channel(declared)) == (DECLARER, "U0SEC1", "U0ADMIN", "U0ROT", "U0ONCALL")


class NoPrivate(InMemoryIncidentConversation):
    """Slack refuses every private channel, as it does without the scope to create one."""

    async def create(self, name: ConversationName, *, private: bool) -> OperationResult[ConversationReference]:
        if private:
            return OperationResult.permanent_error("Slack create failed: missing_scope", "missing_scope")
        return await super().create(name, private=private)


async def test_a_refused_private_conversation_is_never_replaced_by_a_public_one() -> None:
    world = _world(conversations=NoPrivate(tenant=SLACK_TENANT, open_ids=[ANNOUNCEMENTS], groups=GROUPS))

    declared = await _declare(world, _request(security_incident=True), policy=PRIVATE)

    assert declared.conversation.outcome is StageOutcome.FAILED
    assert declared.incident.conversation is None
    assert world.conversations.created_names == []
    assert world.conversations.posts_in(ANNOUNCED_IN) == ()


async def test_declaring_a_private_incident_again_keeps_its_conversation_and_announces_once() -> None:
    world = _world()
    request = _request(security_incident=True)

    first = await _declare(world, request, policy=PRIVATE)
    again = await _declare(world, request, policy=PRIVATE)

    assert _channel(again) == _channel(first)
    assert len(world.conversations.created_names) == 1
    assert len(world.conversations.posts_in(ANNOUNCED_IN)) == 1
