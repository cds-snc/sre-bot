"""An incident card projector over in-memory fakes, for the response services that refresh the card.

The renderer writes the record's title and status into the card's text, so a test reads
what the card shows; claims run over the in-memory conditional-write store.
"""

from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation, InMemoryIncidentStore
from features.incident.core.api import MessageReference
from features.incident.response.adapters.claims import ThreadedClaims
from features.incident.response.service.card import CardProjector, IncidentCard, RenderedCard
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from tests.factories.incident import binding_on


class StatusCardRenderer:
    """Renders ``<title> | <status>`` and no blocks."""

    def render(self, card: IncidentCard, languages: tuple[str, ...]) -> RenderedCard:
        return RenderedCard(text=f"{card.title} | {card.status.value}", blocks=())


class _Languages:
    def shared_languages(self, *, system: WorkplaceSystem, tenant: str, conversation_id: str) -> tuple[str, ...]:
        return ("en-US", "fr-FR")

    def reply_languages(self, user_locale: str | None) -> tuple[str, ...]:
        return ("en-US",)


def card_projector(
    incidents: InMemoryIncidentStore, conversations: InMemoryIncidentConversation, *, attempts: int = 3
) -> CardProjector:
    """A projector over the fakes with ``StatusCardRenderer``, both languages and ``attempts`` refresh attempts."""
    return CardProjector(
        incidents=incidents,
        conversations=conversations,
        claims=ThreadedClaims(InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)),
        renderer=StatusCardRenderer(),
        languages=_Languages(),
        lookup_messages=50,
        refresh_attempts=attempts,
    )


async def bind_with_card(
    incidents: InMemoryIncidentStore, conversations: InMemoryIncidentConversation, channel_id: str, incident_id: str
) -> MessageReference:
    """Bind the seeded ``incident_id`` to ``channel_id`` as its primary conversation and post its card."""
    attached = await incidents.attach_conversation(incident_id, binding_on(channel_id, incident_id))
    assert attached.data is not None, attached
    posted = await card_projector(incidents, conversations).ensure(attached.data)
    assert posted.data is not None, posted
    return posted.data
