"""``CardProjector.ensure``: one incident card per bound conversation, posted once, pinned, its reference stored.

Runs over the core in-memory fakes (incident store with its bindings, conversation
with its messages, tags and pins, each held to its adapter by a core suite), real
claims (``ThreadedClaims`` over the in-memory conditional-write store) and a
test-local renderer that names the record it rendered. A test-local conversation
subclass fails one call where a test needs it: a post that reaches Slack but answers
an error (the uncertain post), a pin refused for a missing scope.

Rules under test: the card is
posted once per active binding and tagged so the bot can find it again; its reference
is stored on the binding by compare-and-set; a rerun returns the stored card and posts
nothing; after an uncertain post the bot's own tagged card is found and stored instead
of a second post; a lookup that fails posts nothing (a late card over a duplicate); a failed pin is logged and does not fail the card; without a bound
conversation there is no card.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from structlog.testing import capture_logs

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.workplace import WorkplaceSystem
from features.incident.common.vocabulary import IncidentStatus
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation, InMemoryIncidentStore
from features.incident.core.api import (
    BindingKind,
    ConversationReference,
    Incident,
    IncidentBinding,
    MessageReference,
    MessageTag,
)
from features.incident.response.adapters.claims import ThreadedClaims
from features.incident.response.service.card import (
    CARD_TAG_KIND,
    CardProjector,
    IncidentCard,
    RenderedCard,
)
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from tests.factories.incident import SLACK_TENANT

pytestmark = pytest.mark.unit

AT = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)
CHANNEL = ConversationReference(system=WorkplaceSystem.SLACK, tenant=SLACK_TENANT, vendor_id="C0INCIDENT")


class Languages:
    def shared_languages(self, *, system: WorkplaceSystem, tenant: str, conversation_id: str) -> tuple[str, ...]:
        return ("en-US", "fr-FR")

    def reply_languages(self, user_locale: str | None) -> tuple[str, ...]:
        return ("en-US",)


class Renderer:
    """Renders the card's title and the languages it was asked for, so a test sees both."""

    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        return RenderedCard(
            text=f"card {card.title} [{', '.join(languages)}]",
            blocks=({"type": "section", "text": {"type": "mrkdwn", "text": card.title}},),
        )


class UncertainPost(InMemoryIncidentConversation):
    """Posts the message, then answers a timeout, as a Slack call that lands but whose answer is lost."""

    async def post(self, conversation, text, **kwargs):  # type: ignore[no-untyped-def,override]
        await super().post(conversation, text, **kwargs)
        return OperationResult.transient_error("timed out")


class NoPinScope(InMemoryIncidentConversation):
    """Refuses every pin as Slack does without pins:write."""

    async def pin(self, message: MessageReference) -> OperationResult[None]:
        return OperationResult.permanent_error("missing_scope", ErrorCode.UNAUTHORIZED)


class FailingLookup(InMemoryIncidentConversation):
    """Fails the own-card lookup, as a history read refused or timed out, while ``failing`` is set."""

    failing = True

    async def find_own_message(self, conversation, tag, *, max_messages):  # type: ignore[no-untyped-def,override]
        if self.failing:
            return OperationResult.transient_error("history read timed out")
        return await super().find_own_message(conversation, tag, max_messages=max_messages)


class FailingPost(InMemoryIncidentConversation):
    """Refuses posts, posting nothing, while ``failing`` is set."""

    failing = True

    async def post(self, conversation, text, **kwargs):  # type: ignore[no-untyped-def,override]
        if self.failing:
            return OperationResult.transient_error("rate limited")
        return await super().post(conversation, text, **kwargs)


@dataclass
class World:
    incidents: InMemoryIncidentStore
    conversations: InMemoryIncidentConversation
    claims: ThreadedClaims

    def cards(self) -> CardProjector:
        return CardProjector(
            incidents=self.incidents,
            conversations=self.conversations,
            claims=self.claims,
            renderer=Renderer(),
            languages=Languages(),
            lookup_messages=50,
            refresh_attempts=3,
        )


def _world(conversations: InMemoryIncidentConversation | None = None) -> World:
    return World(
        incidents=InMemoryIncidentStore(),
        conversations=conversations
        if conversations is not None
        else InMemoryIncidentConversation(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id]),
        claims=ThreadedClaims(InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)),
    )


async def _bound_incident(world: World) -> Incident:
    created = await world.incidents.create(
        Incident(
            id="inc-1",
            title="Payments down",
            status=IncidentStatus.OPEN,
            declared_by="U0DECLARER",
            declared_at=AT,
            security_incident=False,
        )
    )
    assert created.data is not None
    binding = IncidentBinding(
        incident_id="inc-1",
        kind=BindingKind.CHAT_CONVERSATION,
        system=CHANNEL.system,
        tenant=CHANNEL.tenant,
        vendor_id=CHANNEL.vendor_id,
        primary=True,
        bound_by="U0DECLARER",
        bound_at=AT,
    )
    attached = await world.incidents.attach_conversation("inc-1", binding)
    assert attached.data is not None
    return attached.data


async def _stored_card(world: World) -> MessageReference | None:
    bindings = (await world.incidents.list_bindings("inc-1")).data
    assert bindings is not None
    [binding] = bindings
    return binding.card


async def test_ensure_posts_one_tagged_card_rendered_in_the_conversation_languages_and_stores_it() -> None:
    world = _world()
    incident = await _bound_incident(world)

    result = await world.cards().ensure(incident)

    assert result.is_success
    card = result.data
    assert card is not None
    held = world.conversations.message(card)
    assert held.text == "card Payments down [en-US, fr-FR]"
    assert held.tag == MessageTag(CARD_TAG_KIND, "inc-1")
    assert await _stored_card(world) == card


async def test_ensure_pins_the_card() -> None:
    world = _world()
    incident = await _bound_incident(world)

    card = (await world.cards().ensure(incident)).data

    assert card is not None
    assert world.conversations.pinned_in(CHANNEL) == (card.message_id,)


async def test_a_rerun_returns_the_stored_card_and_posts_nothing() -> None:
    world = _world()
    incident = await _bound_incident(world)
    first = (await world.cards().ensure(incident)).data

    second = await world.cards().ensure(incident)

    assert second.data == first
    assert len(world.conversations.posts_in(CHANNEL)) == 1


async def test_after_an_uncertain_post_the_rerun_finds_the_bots_own_card_instead_of_posting_again() -> None:
    world = _world(UncertainPost(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id]))
    incident = await _bound_incident(world)

    failed = await world.cards().ensure(incident)
    recovered = await world.cards().ensure(incident)

    assert not failed.is_success
    assert recovered.is_success
    assert recovered.data is not None
    assert len(world.conversations.posts_in(CHANNEL)) == 1
    assert await _stored_card(world) == recovered.data


async def test_a_failed_post_stores_nothing_and_releases_its_claim_so_a_rerun_posts() -> None:
    conversations = FailingPost(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id])
    world = _world(conversations)
    incident = await _bound_incident(world)

    failed = await world.cards().ensure(incident)
    stored_after_failure = await _stored_card(world)
    conversations.failing = False
    rerun = await world.cards().ensure(incident)

    assert not failed.is_success
    assert stored_after_failure is None
    assert rerun.is_success
    assert rerun.data is not None
    assert await _stored_card(world) == rerun.data


async def test_a_failed_lookup_posts_nothing_and_a_rerun_posts_once_the_lookup_answers() -> None:
    conversations = FailingLookup(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id])
    world = _world(conversations)
    incident = await _bound_incident(world)

    with capture_logs() as logs:
        failed = await world.cards().ensure(incident)
    posted_after_failure = len(conversations.posts_in(CHANNEL))
    conversations.failing = False
    rerun = await world.cards().ensure(incident)

    assert not failed.is_success
    assert posted_after_failure == 0
    assert [log["event"] for log in logs if log["event"].startswith("incident_card_")] == ["incident_card_lookup_failed"]
    assert rerun.is_success
    assert len(conversations.posts_in(CHANNEL)) == 1


async def test_a_refused_pin_is_logged_and_the_card_still_stored() -> None:
    world = _world(NoPinScope(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id]))
    incident = await _bound_incident(world)

    with capture_logs() as logs:
        result = await world.cards().ensure(incident)

    assert result.is_success
    assert await _stored_card(world) == result.data
    [failed] = [log for log in logs if log["event"] == "incident_card_pin_failed"]
    assert failed["error_code"] == ErrorCode.UNAUTHORIZED
    assert failed["incident_id"] == "inc-1"


async def test_an_incident_without_a_conversation_gets_no_card() -> None:
    world = _world()
    created = await world.incidents.create(
        Incident(
            id="inc-2",
            title="API only",
            status=IncidentStatus.OPEN,
            declared_by="U0DECLARER",
            declared_at=AT,
            security_incident=False,
        )
    )
    assert created.data is not None

    result = await world.cards().ensure(created.data)

    assert result.is_success
    assert result.data is None
