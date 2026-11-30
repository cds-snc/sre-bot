"""EN/FR parity of the catalogue, and every outcome worded through the real translation service."""

from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from features.notify_key_leak import plugin
from features.notify_key_leak.domain import Outcome
from infrastructure.i18n import get_translation_service
from server.i18n.translator import CatalogueTranslator
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service

pytestmark = pytest.mark.unit

LOCALES = Path(plugin.__file__).parent / "locales"


@pytest.fixture
def translator() -> Iterator[CatalogueTranslator]:
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield CatalogueTranslator(get_translation_service())
    reset_translation_service()


def _keys(language: str) -> set[str]:
    data = yaml.safe_load((LOCALES / f"notify_key_leak.{language}.yml").read_text(encoding="utf-8"))
    return set(data["notify_key_leak"])


def test_both_languages_have_the_same_keys() -> None:
    assert _keys("en-US") == _keys("fr-FR")


@pytest.mark.parametrize("language", ["en-US", "fr-FR"])
def test_every_outcome_is_worded(translator: CatalogueTranslator, language: str) -> None:
    keys = [f"{outcome}.{part}" for outcome in Outcome for part in ("title", "result")] + ["unknown"]
    for key in keys:
        assert not translator.translate(f"notify_key_leak.{key}", language).startswith("notify_key_leak.")
    facts = translator.translate("notify_key_leak.facts", language, key_name="k1", service_id="s1", location="l1")
    assert all(value in facts for value in ("k1", "s1", "l1"))
