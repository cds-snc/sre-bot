"""Integration test: the on-call capability's catalogue is found through plugin discovery, as the lifespan finds it.

Plugins load from the installed entry points, the same call the lifespan makes, and the
``register_i18n_resources`` hook runs over a fresh registry. The collected specs are then loaded
strictly into a fresh translation service and read through the host's translator. Assertions are on
the on-call spec (owner, domain, required) and on a key answered in English and French, so a broken
entry point or hookimpl fails here even though the view's unit tests call the hookimpl directly.
"""

from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest

from infrastructure.i18n import I18nResourceRegistry, get_translation_service
from server.i18n.translator import CatalogueTranslator
from server.plugins.manager import get_plugin_manager, load_plugins
from tests.factories.i18n import reset_translation_service

pytestmark = pytest.mark.integration


@pytest.fixture
def registry() -> Iterator[I18nResourceRegistry]:
    plugin_manager = get_plugin_manager()
    load_plugins(plugin_manager, (), MagicMock())
    collected = I18nResourceRegistry()
    plugin_manager.hook.register_i18n_resources(registry=collected)
    reset_translation_service()
    yield collected
    reset_translation_service()


def test_the_oncall_catalogue_is_registered_through_plugin_discovery(registry: I18nResourceRegistry) -> None:
    (spec,) = [spec for spec in registry.list_specs() if spec.owner == "capabilities.oncall"]

    assert spec.domain == "oncall"
    assert spec.required is True


def test_the_discovered_catalogue_answers_in_english_and_french(registry: I18nResourceRegistry) -> None:
    result = get_translation_service().initialize(resources=registry.list_specs(), strict=True)
    translator = CatalogueTranslator(get_translation_service())

    assert result.is_success, result.message
    assert translator.translate("oncall.view.title", "en-US") == "User rotation"
    assert translator.translate("oncall.view.title", "fr-FR") == "Rotation d'utilisateurs"
