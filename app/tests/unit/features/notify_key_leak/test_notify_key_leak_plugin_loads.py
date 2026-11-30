"""Unit tests for the plugin and its handler, as boot and the webhooks inbox use them.

The handler opens a scope on a real svcs registry holding the contract fakes; Notify and Slack are
not configured in it, so no client is built.
"""

import importlib.metadata
from datetime import UTC, datetime

import pytest
import svcs

from capabilities.webhooks.api import EventContext, EventHandler, EventType, InboundEvent, Notification
from contracts.i18n.translator import Translator as TranslatorContract
from contracts.languages import MultilingualText
from contracts.operations import ErrorCode, OperationStatus
from contracts.plugins.namespace import PLUGIN_NAMESPACE
from features.notify_key_leak import plugin
from features.notify_key_leak.entrypoints.webhooks import HANDLER_ID
from integrations.notify.settings import get_notify_settings
from server.services import SvcsServiceScopeOpener
from tests.fixtures.service_registry import build_fake_service_registry
from tests.unit.features.notify_key_leak.conftest import Steps, Translator, message

pytestmark = pytest.mark.unit


def test_the_entry_point_names_the_plugin_module() -> None:
    (entry_point,) = (e for e in importlib.metadata.entry_points(group=PLUGIN_NAMESPACE) if e.name == "notify_key_leak")

    assert entry_point.load() is plugin


def test_the_plugin_contributes_one_handler_and_requires_nothing() -> None:
    """An optional vendor is no requirement: local and ci configure no Notify tenant."""
    (handler,) = plugin.register_webhook_handlers()

    assert isinstance(handler, EventHandler)
    assert handler.handler_id == HANDLER_ID == "notify_key_leak.revoke"
    assert plugin.register_requirements() == ()


async def test_the_handler_reads_the_message_and_answers_from_the_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no Notify tenant and no channel, the report is refused and the missing channel is named."""
    get_notify_settings.cache_clear()
    monkeypatch.setenv("NOTIFY_API_KEY_LEAK__CHANNEL_ID", "")
    registry: svcs.Registry = build_fake_service_registry()
    registry.register_value(TranslatorContract, Translator())
    (handler,) = plugin.register_webhook_handlers()
    text = MultilingualText((("en-US", "Leaked"),))
    event = InboundEvent(
        id="m-1",
        source="ref-1",
        type=EventType.NOTIFICATION,
        time=datetime(2026, 11, 30, tzinfo=UTC),
        data=Notification(title=text, summary=text, attributes={"message": message()}),
    )
    context = EventContext("webhooks:ref-1:m-1", SvcsServiceScopeOpener(registry), Steps())

    result = await handler.handle(event, context)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.CONFIG_NOT_CONFIGURED)
