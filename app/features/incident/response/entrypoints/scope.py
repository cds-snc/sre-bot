"""The service scope the response entry points open for one incident command, and the instance language policy."""

from collections.abc import Generator
from contextlib import contextmanager

from contracts.coordination import ConditionalWriteStore
from contracts.languages import LanguagePolicy
from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentStore,
    build_incident_store,
    find_incident_for_conversation,
)
from features.incident.response import providers
from features.incident.response.service.card import CardProjector, CardRenderer


@contextmanager
def incident_scope(scopes: ServiceScopeOpener, channel_id: str) -> Generator[tuple[IncidentStore, ConversationReference]]:
    """Open one service scope; yield the incident store built in it and the channel's conversation reference.

    The Slack tenant is present, since the entry points register nothing without it.
    """
    with scopes.create_scope() as services:
        systems = services.get(ConfiguredSystems)
        incidents = build_incident_store(services.get(RecordStore), systems, get_incident_core_settings())
        tenant = systems.tenants()[WorkplaceSystem.SLACK]
        yield incidents, ConversationReference(system=WorkplaceSystem.SLACK, tenant=tenant, vendor_id=channel_id)


@contextmanager
def incident_card_scope(
    scopes: ServiceScopeOpener, channel_id: str, renderer: CardRenderer
) -> Generator[tuple[IncidentStore, ConversationReference, CardProjector]]:
    """Like ``incident_scope``, also yielding the projector that keeps the incident's cards current, built in that scope."""
    with scopes.create_scope() as services:
        systems = services.get(ConfiguredSystems)
        incidents = build_incident_store(services.get(RecordStore), systems, get_incident_core_settings())
        tenant = systems.tenants()[WorkplaceSystem.SLACK]
        cards = providers.card_projector(
            incidents,
            providers.incident_conversation(),
            providers.claims(services.get(ConditionalWriteStore)),
            services.get(LanguagePolicy),
            renderer,
        )
        yield incidents, ConversationReference(system=WorkplaceSystem.SLACK, tenant=tenant, vendor_id=channel_id), cards


def language_policy(scopes: ServiceScopeOpener) -> LanguagePolicy:
    """Resolve the instance language policy (decisions/languages.md); it holds no per-scope state."""
    with scopes.create_scope() as services:
        return services.get(LanguagePolicy)


def shared_languages(policy: LanguagePolicy, conversation: ConversationReference) -> tuple[str, ...]:
    """The languages, in order, of a message posted to ``conversation``."""
    return policy.shared_languages(system=conversation.system, tenant=conversation.tenant, conversation_id=conversation.vendor_id)


async def find_card_incident(
    incidents: IncidentStore, conversation: ConversationReference, incident_id: str
) -> OperationResult[Incident]:
    """Find the channel's incident as the commands do, refusing a card whose incident is no longer the channel's.

    A card button carries its incident's id; a channel now bound to another incident (its
    conversation rebound) answers ``NOT_AN_INCIDENT`` rather than act on an incident the
    card does not show.
    """
    found = await find_incident_for_conversation(incidents, conversation)
    if found.is_success and found.data is not None and found.data.id != incident_id:
        return OperationResult.permanent_error("the card's incident is not the channel's", error_code=ErrorCode.NOT_AN_INCIDENT)
    return found
