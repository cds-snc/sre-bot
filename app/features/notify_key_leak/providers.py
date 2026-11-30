"""Feature-local wiring: builds the response from the scope's contracts and this feature's adapters."""

from contracts.i18n.translator import Translator
from contracts.languages import LanguagePolicy
from contracts.services import ServiceResolver
from contracts.workplace import ConfiguredSystems, WorkplaceSystem
from features.notify_key_leak.adapters.notify import build_key_revoker
from features.notify_key_leak.adapters.slack import build_outcome_announcer
from features.notify_key_leak.domain import Conversation
from features.notify_key_leak.service import KeyLeakResponse
from features.notify_key_leak.settings import get_notify_api_key_leak_settings


def announcement_conversation(systems: ConfiguredSystems, channel_id: str) -> Conversation | None:
    """The configured channel as a workplace reference; None with no channel or no Slack tenant."""
    tenant = systems.tenants().get(WorkplaceSystem.SLACK)
    if tenant is None or not channel_id:
        return None
    return Conversation(WorkplaceSystem.SLACK, tenant, channel_id)


def key_leak_response(services: ServiceResolver) -> KeyLeakResponse:
    """The response for one delivery."""
    settings = get_notify_api_key_leak_settings()
    return KeyLeakResponse(
        revoker=build_key_revoker(settings),
        announcer=build_outcome_announcer(settings),
        conversation=announcement_conversation(services.get(ConfiguredSystems), settings.channel_id),
        languages=services.get(LanguagePolicy),
        translator=services.get(Translator),
        max_value_chars=settings.max_value_chars,
    )
