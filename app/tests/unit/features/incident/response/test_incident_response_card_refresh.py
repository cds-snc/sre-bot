"""``CardProjector.refresh``: every active card rebuilt from the record until it shows the newest one.

Runs over the core in-memory fakes (incident store with its bindings, conversation
with its messages, tags and pins), real claims (``ThreadedClaims`` over the in-memory
conditional-write store) and a test-local renderer that writes the record's title and
status into the card's text, so a test reads what the card shows. Test-local
subclasses make one thing happen at a chosen moment: a second change landing while the
first change's card is being edited, a binding archived after the first listing, a
lookup that finds the deleted card itself, a post refused.

Rules under test: refresh edits the stored card in place from the record; changes made
at the same time settle on the newest record in either order; a refresh out of attempts
is logged and still succeeds; a card someone deleted is posted again, pinned and its
reference replaced by compare-and-set on the deleted card's id, never by the deleted
card itself; a deleted card that cannot be posted again leaves no card to thread under;
an archived conversation is left as it is and logged; a binding archived between
attempts is not edited again; without a card nothing is posted.
"""

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from structlog.testing import capture_logs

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
    CARD_REFRESH_UNSETTLED,
    CARD_REPOST_FAILED,
    CARD_TAG_KIND,
    CardProjector,
    CardRefresh,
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
    """Writes the record's title and status, so a test reads what the card shows."""

    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        return RenderedCard(text=f"{card.title} | {card.status.value}", blocks=())


class ChangeDuringEdit(InMemoryIncidentConversation):
    """Runs ``during`` once, inside the first card edit, as another change committing while this one renders."""

    during = None

    async def update(self, message, text, **kwargs):  # type: ignore[no-untyped-def,override]
        result = await super().update(message, text, **kwargs)
        if self.during is not None:
            during, self.during = self.during, None
            await during()
        return result


class FindsTheDeletedCard(InMemoryIncidentConversation):
    """Answers the own-card lookup with ``found``, as a history read still showing the deleted card."""

    found: MessageReference | None = None

    async def find_own_message(self, conversation, tag, *, max_messages):  # type: ignore[no-untyped-def,override]
        return OperationResult.success(self.found)


class RefusesPosts(InMemoryIncidentConversation):
    """Refuses every post, posting nothing."""

    async def post(self, conversation, text, **kwargs):  # type: ignore[no-untyped-def,override]
        return OperationResult.transient_error("rate limited")


class ArchivesAfterFirstListing(InMemoryIncidentStore):
    """Lists the bindings as archived from the second listing on, as a rebind archiving the conversation's binding."""

    listings = 0

    async def list_bindings(self, incident_id: str) -> OperationResult[Sequence[IncidentBinding]]:
        listed = await super().list_bindings(incident_id)
        self.listings += 1
        if self.listings == 1 or listed.data is None:
            return listed
        return OperationResult.success(tuple(dataclasses.replace(binding, archived_at=AT) for binding in listed.data))


@dataclass
class World:
    incidents: InMemoryIncidentStore
    conversations: InMemoryIncidentConversation
    claims: ThreadedClaims

    def cards(self, *, attempts: int = 3) -> CardProjector:
        return CardProjector(
            incidents=self.incidents,
            conversations=self.conversations,
            claims=self.claims,
            renderer=Renderer(),
            languages=Languages(),
            lookup_messages=50,
            refresh_attempts=attempts,
        )


def _world(conversations: InMemoryIncidentConversation | None = None, incidents: InMemoryIncidentStore | None = None) -> World:
    return World(
        incidents=incidents if incidents is not None else InMemoryIncidentStore(),
        conversations=conversations
        if conversations is not None
        else InMemoryIncidentConversation(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id]),
        claims=ThreadedClaims(InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)),
    )


async def _incident_with_card(world: World) -> tuple[Incident, MessageReference]:
    """An open incident bound to ``CHANNEL`` whose card ensure posted."""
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
    card = (await world.cards().ensure(attached.data)).data
    assert card is not None
    return attached.data, card


async def _set_status(world: World, status: IncidentStatus) -> Incident:
    written = await world.incidents.set_status("inc-1", status, at=AT)
    assert written.data is not None
    return written.data


async def _stored_card(world: World) -> MessageReference | None:
    bindings = (await world.incidents.list_bindings("inc-1")).data
    assert bindings is not None
    [binding] = bindings
    return binding.card


async def test_refresh_edits_the_card_in_place_from_the_record_and_returns_it() -> None:
    world = _world()
    _, card = await _incident_with_card(world)
    changed = await _set_status(world, IncidentStatus.IN_PROGRESS)

    result = await world.cards().refresh(changed)

    assert result.is_success
    assert result.data == CardRefresh(card=card, settled=True)
    assert world.conversations.message(card).text == "Payments down | In Progress"
    assert await _stored_card(world) == card


@pytest.mark.parametrize("stale_first", [True, False])
async def test_two_changes_settle_on_the_newest_record_in_either_order(stale_first: bool) -> None:
    """Each change refreshes with the record it wrote; the record holds the second, so the card must show it."""
    world = _world()
    _, card = await _incident_with_card(world)
    first = await _set_status(world, IncidentStatus.IN_PROGRESS)
    second = await _set_status(world, IncidentStatus.READY_TO_BE_REVIEWED)
    cards = world.cards()

    for incident in (first, second) if stale_first else (second, first):
        await cards.refresh(incident)

    assert world.conversations.message(card).text == "Payments down | Ready to be Reviewed"


async def test_a_change_landing_while_the_card_is_edited_is_rendered_by_the_next_attempt() -> None:
    conversations = ChangeDuringEdit(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id])
    world = _world(conversations)
    _, card = await _incident_with_card(world)
    changed = await _set_status(world, IncidentStatus.IN_PROGRESS)

    async def later_change() -> None:
        await _set_status(world, IncidentStatus.CLOSED)

    conversations.during = later_change
    await world.cards().refresh(changed)

    assert world.conversations.message(card).text == "Payments down | Closed"


async def test_a_refresh_out_of_attempts_is_logged_and_still_succeeds() -> None:
    conversations = ChangeDuringEdit(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id])
    world = _world(conversations)
    _, card = await _incident_with_card(world)
    changed = await _set_status(world, IncidentStatus.IN_PROGRESS)

    async def later_change() -> None:
        await _set_status(world, IncidentStatus.CLOSED)

    conversations.during = later_change
    with capture_logs() as logs:
        result = await world.cards(attempts=1).refresh(changed)

    assert result.is_success
    assert result.data == CardRefresh(card=card, settled=False, error_code=CARD_REFRESH_UNSETTLED)
    assert world.conversations.message(card).text == "Payments down | In Progress"
    assert [log["attempts"] for log in logs if log["event"] == "incident_card_refresh_unsettled"] == [1]


async def test_a_deleted_card_is_posted_again_pinned_and_its_reference_replaced() -> None:
    world = _world()
    _, card = await _incident_with_card(world)
    world.conversations.delete_message(card)
    changed = await _set_status(world, IncidentStatus.IN_PROGRESS)

    result = await world.cards().refresh(changed)

    reposted = result.data.card if result.data is not None else None
    assert reposted is not None
    assert reposted != card
    assert world.conversations.message(reposted).text == "Payments down | In Progress"
    assert world.conversations.pinned_in(CHANNEL) == (reposted.message_id,)
    assert await _stored_card(world) == reposted


async def test_the_lookup_finding_the_deleted_card_itself_still_posts_a_new_one() -> None:
    conversations = FindsTheDeletedCard(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id])
    world = _world(conversations)
    _, card = await _incident_with_card(world)
    conversations.found = card
    world.conversations.delete_message(card)

    result = await world.cards().refresh(await _set_status(world, IncidentStatus.IN_PROGRESS))

    assert result.data is not None and result.data.card is not None
    assert result.data.card.message_id != card.message_id
    assert await _stored_card(world) == result.data.card


async def test_a_deleted_card_that_cannot_be_posted_again_leaves_no_card_to_thread_under() -> None:
    conversations = RefusesPosts(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id])
    world = _world()
    _, card = await _incident_with_card(world)
    world.conversations.delete_message(card)
    world.conversations = conversations

    result = await world.cards().refresh(await _set_status(world, IncidentStatus.IN_PROGRESS))

    assert result.is_success
    assert result.data == CardRefresh(card=None, settled=False, error_code=CARD_REPOST_FAILED)
    assert await _stored_card(world) == card


async def test_an_archived_conversation_is_left_as_it_is_and_logged() -> None:
    world = _world()
    _, card = await _incident_with_card(world)
    await world.conversations.archive(CHANNEL)

    with capture_logs() as logs:
        result = await world.cards().refresh(await _set_status(world, IncidentStatus.CLOSED))

    assert result.is_success
    assert result.data == CardRefresh(card=card, settled=True)
    assert world.conversations.message(card).text == "Payments down | Open"
    assert "incident_card_not_writable" in [log["event"] for log in logs]


async def test_a_binding_archived_between_attempts_is_not_edited_again() -> None:
    conversations = ChangeDuringEdit(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id])
    world = _world(conversations, ArchivesAfterFirstListing())
    _, card = await _incident_with_card(world)
    assert isinstance(world.incidents, ArchivesAfterFirstListing)
    world.incidents.listings = 0
    changed = await _set_status(world, IncidentStatus.IN_PROGRESS)

    async def later_change() -> None:
        await _set_status(world, IncidentStatus.CLOSED)

    conversations.during = later_change
    result = await world.cards().refresh(changed)

    assert result.is_success
    assert result.data == CardRefresh(card=None, settled=True)
    assert world.conversations.message(card).text == "Payments down | In Progress"


async def test_without_a_card_refresh_posts_nothing() -> None:
    world = _world()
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

    result = await world.cards().refresh(created.data)

    assert result.is_success
    assert result.data == CardRefresh(card=None, settled=True)
    assert world.conversations.blocks_in(CHANNEL) == ()


class FailingReread(InMemoryIncidentStore):
    """Fails every record read once ``failing`` is set, as a throttled read."""

    failing = False

    async def get(self, incident_id: str) -> OperationResult[Incident]:
        if self.failing:
            return OperationResult.transient_error("throttled", "ProvisionedThroughputExceededException")
        return await super().get(incident_id)


class RefusesEdits(InMemoryIncidentConversation):
    """Refuses every edit as a rate limit the client already retried; counts the edits asked for."""

    edits = 0

    async def update(self, message, text, **kwargs):  # type: ignore[no-untyped-def,override]
        self.edits += 1
        return OperationResult.transient_error("rate limited", "ratelimited")


class StaleFirstListing(InMemoryIncidentStore):
    """Answers the next listing with ``stale``, as a run that listed before another run replaced the card."""

    stale: Sequence[IncidentBinding] | None = None

    async def list_bindings(self, incident_id: str) -> OperationResult[Sequence[IncidentBinding]]:
        if self.stale is not None:
            stale, self.stale = self.stale, None
            return OperationResult.success(tuple(stale))
        return await super().list_bindings(incident_id)


async def test_a_failed_reread_is_reported_unsettled_and_keeps_the_card_to_thread_under() -> None:
    store = FailingReread()
    world = _world(incidents=store)
    _, card = await _incident_with_card(world)
    changed = await _set_status(world, IncidentStatus.IN_PROGRESS)
    store.failing = True

    result = await world.cards().refresh(changed)

    assert result.data == CardRefresh(card=card, settled=False, error_code="ProvisionedThroughputExceededException")
    assert world.conversations.message(card).text == "Payments down | In Progress"


async def test_a_refused_edit_is_reported_unsettled_not_retried_and_keeps_the_card() -> None:
    world = _world()
    _, card = await _incident_with_card(world)
    refusing = RefusesEdits(tenant=SLACK_TENANT, open_ids=[CHANNEL.vendor_id])
    world.conversations = refusing

    result = await world.cards().refresh(await _set_status(world, IncidentStatus.IN_PROGRESS))

    assert result.data == CardRefresh(card=card, settled=False, error_code="ratelimited")
    assert refusing.edits == 1


async def test_a_replacement_another_run_posted_is_rendered_and_threaded_under() -> None:
    store = StaleFirstListing()
    world = _world(incidents=store)
    _, card = await _incident_with_card(world)
    before = (await store.list_bindings("inc-1")).data
    assert before is not None
    world.conversations.delete_message(card)
    first = await world.cards().refresh(await _set_status(world, IncidentStatus.IN_PROGRESS))
    assert first.data is not None and first.data.card is not None
    replacement = first.data.card
    store.stale = before

    second = await world.cards().refresh(await _set_status(world, IncidentStatus.CLOSED))

    assert second.data == CardRefresh(card=replacement, settled=True)
    assert world.conversations.message(replacement).text == "Payments down | Closed"


async def test_a_recovered_card_is_edited_to_the_record_before_it_is_kept() -> None:
    world = _world()
    _, card = await _incident_with_card(world)
    world.conversations.delete_message(card)
    earlier = await world.conversations.post(CHANNEL, "Payments down | Open", tag=MessageTag(CARD_TAG_KIND, "inc-1"))
    assert earlier.data is not None

    result = await world.cards().refresh(await _set_status(world, IncidentStatus.IN_PROGRESS))

    assert result.data == CardRefresh(card=earlier.data, settled=True)
    assert world.conversations.message(earlier.data).text == "Payments down | In Progress"
