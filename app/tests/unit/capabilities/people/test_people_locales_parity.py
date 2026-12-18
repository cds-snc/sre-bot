"""EN/FR parity of the people capability's catalogue (decisions/i18n.md parity gate).

Reads the YAML files the plugin registers; the assertions pin identical keys in both languages and
that every key the link notice reads is in the catalogue.
"""

from pathlib import Path

import pytest
import yaml

import capabilities.people as people_pkg
from capabilities.people.service import NOTICE_KEYS

pytestmark = pytest.mark.unit

LOCALES = Path(people_pkg.__file__).parent / "locales"


def _keys(language: str) -> set[str]:
    data = yaml.safe_load((LOCALES / f"people.{language}.yml").read_text(encoding="utf-8"))
    return {f"people.{key}" for key in data["people"]}


def test_en_and_fr_catalogues_have_identical_keys() -> None:
    assert _keys("en-US") == _keys("fr-FR")


def test_every_key_the_link_notice_reads_is_in_the_catalogue() -> None:
    assert set(NOTICE_KEYS) <= _keys("en-US")
