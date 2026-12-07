"""The service scope the postmortem entry points open for one incident conversation, and the instance language policy."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass

from contracts.languages import LanguagePolicy
from contracts.records import RecordStore
from contracts.services import ServiceScopeOpener
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import ConversationReference, IncidentStore, build_incident_store


@dataclass(frozen=True)
class IncidentScope:
    """The incident store built in one service scope, the channel's conversation and the calendar's tenant.

    Attributes:
        incidents: The incident store.
        conversation: The Slack conversation the interaction came from.
        meeting_tenant: The Google Workspace tenant the meeting reference names; empty when not configured.
    """

    incidents: IncidentStore
    conversation: ConversationReference
    meeting_tenant: str


@contextmanager
def incident_scope(scopes: ServiceScopeOpener, channel_id: str) -> Generator[IncidentScope]:
    """Open one service scope and yield what a postmortem handler reads in it.

    The Slack tenant must be configured: the handlers answer Slack interactions only.
    """
    with scopes.create_scope() as services:
        systems = services.get(ConfiguredSystems)
        tenants = systems.tenants()
        yield IncidentScope(
            incidents=build_incident_store(services.get(RecordStore), systems, get_incident_core_settings()),
            conversation=ConversationReference(
                system=WorkplaceSystem.SLACK, tenant=tenants[WorkplaceSystem.SLACK], vendor_id=channel_id
            ),
            meeting_tenant=tenants.get(WorkplaceSystem.GOOGLE, ""),
        )


def language_policy(scopes: ServiceScopeOpener) -> LanguagePolicy:
    """Resolve the instance language policy (decisions/languages.md); it holds no per-scope state."""
    with scopes.create_scope() as services:
        return services.get(LanguagePolicy)


def shared_languages(policy: LanguagePolicy, conversation: ConversationReference) -> tuple[str, ...]:
    """The languages, in order, of a message posted to ``conversation``."""
    return policy.shared_languages(system=conversation.system, tenant=conversation.tenant, conversation_id=conversation.vendor_id)
