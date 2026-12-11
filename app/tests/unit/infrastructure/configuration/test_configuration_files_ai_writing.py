"""Tests for the [ai_writing] table in the checked-in configuration files.

The repository's development files are read with the real loader and the capability's slice is
built on them with the .env file disabled and AI_WRITING__MODEL removed. The model is a
deployment's value: base.toml leaves it unset, ci leaves it unset and local names one. The raw
files are also searched for a model left under the vendor's tenant entry.
"""

import tomllib
from collections.abc import Iterator

import pytest

from capabilities.ai_writing.settings import AIWritingSettings
from contracts.configuration import install_configuration_files
from server.configuration.loader import CONFIG_DIR, load_configuration_files

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _files_only(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setitem(AIWritingSettings.model_config, "env_file", None)
    monkeypatch.delenv("AI_WRITING__MODEL", raising=False)
    yield


def test_base_leaves_the_model_unset() -> None:
    assert tomllib.loads((CONFIG_DIR / "base.toml").read_text(encoding="utf-8"))["ai_writing"] == {"model": ""}


def test_local_names_a_model() -> None:
    install_configuration_files(load_configuration_files("local"))

    assert AIWritingSettings().model


def test_ci_leaves_the_model_unset() -> None:
    install_configuration_files(load_configuration_files("ci"))

    assert AIWritingSettings().model == ""


@pytest.mark.parametrize("name", ["base.toml", "local.toml", "ci.toml"])
def test_no_file_names_a_model_under_the_vendor_tenant(name: str) -> None:
    table = tomllib.loads((CONFIG_DIR / name).read_text(encoding="utf-8")).get("openai", {})

    assert "model" not in table.get("tenant", {})
