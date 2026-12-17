"""``declare`` posts the incident card: one pinned card, the declare's only post in the new conversation.

Runs over the core in-memory fakes (incident store and bindings, conversation with
its messages, tags, pins and bookmarks, report, video call, list projection,
placement schedule lookup), the on-call capability's in-memory lookup, real claims
(``ThreadedClaims``) and test-local texts and card renderer that name what they
render. A test-local conversation subclass refuses pins as Slack does without
pins:write. The chat surface carries the card projector, so every declare with a
conversation posts the card.

Rules under test: the new conversation gets one card, pinned and stored on its
binding, and no other post; the bookmarks and the canvas stay; a retry that stores a link
the first run could not create edits the card posted before to show it, while a first
declare edits nothing; nobody on call invited is said
as the card's first thread reply; a rerun with the same key posts no second card; a
refused pin is logged and the declare still succeeds.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from structlog.testing import capture_logs

from capabilities.oncall.adapters.in_memory import InMemoryOnCallLookup
from capabilities.oncall.api import OPSGENIE, OnCallPerson, ScheduleReference
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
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
    ConversationReference,
    Incident,
    MessageReference,
    ReportPlacement,
)
from features.incident.response.adapters.claims import ThreadedClaims
from features.incident.response.service.card import CardProjector, CardRenderer, IncidentCard, RenderedCard
from features.incident.response.service.declare import (
    ChatSurface,
    Declared,
    DeclarePolicy,
    DeclarePorts,
    DeclareRequest,
    declare,
)
from features.incident.response.service.status import StageOutcome
from features.incident.response.settings import SecurityIncidentConversation
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from tests.factories.incident import GOOGLE_TENANT, SLACK_TENANT

pytestmark = pytest.mark.unit

AT = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)
PLACEMENT = ReportPlacement(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="F0PAYMENTS", label="Payments")
SCHEDULE = ScheduleReference(system=OPSGENIE, id="sched-payments")
ALERT = MessageReference(
    system=WorkplaceSystem.SLACK,
    tenant=SLACK_TENANT,
    conversation_id="C0ALERTS",
    message_id="1700000000.000100",
    url="https://slack.example/archives/C0ALERTS/p1700000000000100",
)
POLICY = DeclarePolicy(
    initial_status=IncidentStatus.OPEN,
    production=True,
    announcement_channel_id="",
    security_group_id="",
    admin_group_id="",
    security_incident_conversation=SecurityIncidentConversation.PUBLIC,
    policy_group_id="",
    notify_management_group_id="",
    notify_management_placement_id="",
    conversation_name_attempts=5,
)


class Languages:
    def shared_languages(self, *, system: WorkplaceSystem, tenant: str, conversation_id: str) -> tuple[str, ...]:
        return ("en-US", "fr-FR")

    def reply_languages(self, user_locale: str | None) -> tuple[str, ...]:
        return ("en-US",)


class Texts:
    """Renders each message from its inputs, so a test can tell which post it is."""

    def topic(self, incident: Incident) -> str:
        return f"topic {incident.title}"

    def purpose(self, incident: Incident) -> str:
        return f"purpose {incident.title}"

    def canvas(self, incident: Incident) -> str:
        return f"# canvas {incident.title}"

    def announcement(self, incident: Incident, conversation: ConversationReference, languages: tuple[str, ...]) -> str:
        return f"announce {incident.id}"

    def private_announcement(self, incident: Incident, languages: tuple[str, ...]) -> str:
        return "a security incident"

    def report_bookmark(self) -> str:
        return "Report"

    def report_placeholders(
        self, incident: Incident, conversation: ConversationReference | None, on_call: tuple[OnCallPerson, ...]
    ) -> dict[str, str]:
        return {"{{name}}": incident.title}

    def video_call_bookmark(self) -> str:
        return "Meet"

    def source_alert_bookmark(self) -> str:
        return "Alert"

    def on_call_unavailable(self, incident: Incident, languages: tuple[str, ...]) -> str:
        return "nobody on call invited"


class Renderer:
    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        return RenderedCard(text=f"card {card.title}", blocks=({"type": "section", "text": {"type": "mrkdwn", "text": "x"}},))


class LinkRenderer:
    """Names the video call link too, so a test sees whether the card shows it."""

    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        meet = f" meet {card.video_call_url}" if card.video_call_url else ""
        return RenderedCard(
            text=f"card {card.title}{meet}", blocks=({"type": "section", "text": {"type": "mrkdwn", "text": "x"}},)
        )


class CountedEdits(InMemoryIncidentConversation):
    """Counts each edit of a held message, then behaves as the fake."""

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self.edits = 0

    async def update(
        self, message: MessageReference, text: object, *, blocks: Sequence[Mapping[str, object]] = ()
    ) -> OperationResult[MessageReference]:
        self.edits += 1
        return await super().update(message, text, blocks=blocks)  # type: ignore[arg-type]


class NoPinScope(InMemoryIncidentConversation):
    """Refuses every pin as Slack does without pins:write."""

    async def pin(self, message: MessageReference) -> OperationResult[None]:
        return OperationResult.permanent_error("missing_scope", ErrorCode.UNAUTHORIZED)


@dataclass
class World:
    incidents: InMemoryIncidentStore
    conversations: InMemoryIncidentConversation
    claims: ThreadedClaims
    oncall: InMemoryOnCallLookup
    video_calls: InMemoryVideoCall = field(default_factory=InMemoryVideoCall)
    renderer: CardRenderer = field(default_factory=Renderer)

    def ports(self) -> DeclarePorts:
        return DeclarePorts(
            incidents=self.incidents,
            reports=InMemoryIncidentReport(next_ids=["D0REPORT"]),
            video_calls=self.video_calls,
            projection=InMemoryIncidentListProjection(),
            claims=self.claims,
            schedules=InMemoryPlacementScheduleLookup({"F0PAYMENTS": SCHEDULE}),
            oncall=self.oncall,
            chat=ChatSurface(
                self.conversations,
                tenant=SLACK_TENANT,
                languages=Languages(),
                cards=CardProjector(
                    incidents=self.incidents,
                    conversations=self.conversations,
                    claims=self.claims,
                    renderer=self.renderer,
                    languages=Languages(),
                    lookup_messages=50,
                    refresh_attempts=3,
                ),
            ),
        )


def _world(*, conversations: InMemoryIncidentConversation | None = None, on_call: bool = True) -> World:
    people = (OnCallPerson(email="oncall@example.org", account=None),) if on_call else ()
    return World(
        incidents=InMemoryIncidentStore(),
        conversations=conversations
        if conversations is not None
        else InMemoryIncidentConversation(
            tenant=SLACK_TENANT, open_ids=["C0ALERTS"], accounts={"oncall@example.org": "U0ONCALL"}
        ),
        claims=ThreadedClaims(InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)),
        oncall=InMemoryOnCallLookup(people={SCHEDULE: people}) if on_call else InMemoryOnCallLookup(people={}),
    )


def _request(**changes: object) -> DeclareRequest:
    fields: dict[str, object] = {
        "idempotency_key": "slack:T0SLACK:V0VIEW",
        "title": "Payments down",
        "security_incident": False,
        "declarer": "U0DECLARER",
        "declared_at": AT,
        "placement": PLACEMENT,
        "severity": Severity.SEV2,
        "source_alert": ALERT,
    }
    return DeclareRequest(**(fields | changes))  # type: ignore[arg-type]


async def _declare(world: World) -> Declared:
    result = await declare(_request(), world.ports(), POLICY, Texts())
    assert result.is_success, result.message
    assert result.data is not None
    return result.data


def _channel(declared: Declared) -> ConversationReference:
    assert declared.incident.conversation is not None
    return declared.incident.conversation


async def _card(world: World, incident_id: str) -> MessageReference:
    bindings = (await world.incidents.list_bindings(incident_id)).data
    assert bindings is not None
    [binding] = bindings
    assert binding.card is not None
    return binding.card


async def test_the_card_is_the_only_post_and_is_pinned_and_stored() -> None:
    world = _world()

    declared = await _declare(world)

    channel = _channel(declared)
    assert world.conversations.posts_in(channel) == ("card Payments down",)
    card = await _card(world, declared.incident.id)
    assert world.conversations.pinned_in(channel) == (card.message_id,)
    assert declared.messages.outcome is StageOutcome.DONE


async def test_the_bookmarks_and_the_canvas_stay() -> None:
    world = _world()

    declared = await _declare(world)

    channel = _channel(declared)
    assert [title for title, _ in world.conversations.bookmarks_of(channel)] == ["Report", "Meet", "Alert"]
    assert world.conversations.canvas_of(channel) == "# canvas Payments down"


async def test_nobody_on_call_is_said_as_the_cards_first_thread_reply() -> None:
    world = _world(on_call=False)

    declared = await _declare(world)

    channel = _channel(declared)
    card = await _card(world, declared.incident.id)
    assert world.conversations.posts_in(channel) == ("card Payments down", "nobody on call invited")
    reply = world.conversations.message(MessageReference(card.system, card.tenant, card.conversation_id, "1700000000.000002"))
    assert reply.thread == card.message_id


async def test_a_rerun_with_the_same_key_posts_no_second_card() -> None:
    world = _world()
    declared = await _declare(world)

    await _declare(world)

    assert world.conversations.posts_in(_channel(declared)) == ("card Payments down",)


async def test_a_retry_that_creates_the_video_call_puts_its_link_on_the_card_posted_before() -> None:
    world = _world()
    world.renderer = LinkRenderer()
    world.video_calls = InMemoryVideoCall(fail_with=OperationResult.transient_error("Meet down"))
    first = await _declare(world)
    world.video_calls = InMemoryVideoCall()

    retried = await _declare(world)

    card = await _card(world, first.incident.id)
    assert world.conversations.message(card).text == "card Payments down meet https://meet.google.com/call-1"
    assert world.conversations.posts_in(_channel(retried)) == ("card Payments down",)
    assert retried.messages.outcome is StageOutcome.DONE


async def test_a_first_declare_posts_its_card_with_every_link_and_edits_nothing() -> None:
    conversations = CountedEdits(tenant=SLACK_TENANT, open_ids=["C0ALERTS"], accounts={"oncall@example.org": "U0ONCALL"})
    world = _world(conversations=conversations)
    world.renderer = LinkRenderer()

    declared = await _declare(world)

    assert world.conversations.posts_in(_channel(declared)) == ("card Payments down meet https://meet.google.com/call-1",)
    assert conversations.edits == 0


async def test_a_refused_pin_is_logged_and_declare_succeeds() -> None:
    world = _world(
        conversations=NoPinScope(tenant=SLACK_TENANT, open_ids=["C0ALERTS"], accounts={"oncall@example.org": "U0ONCALL"})
    )

    with capture_logs() as logs:
        declared = await _declare(world)

    assert declared.messages.outcome is StageOutcome.DONE
    assert world.conversations.posts_in(_channel(declared)) == ("card Payments down",)
    assert [log["error_code"] for log in logs if log["event"] == "incident_card_pin_failed"] == [ErrorCode.UNAUTHORIZED]
