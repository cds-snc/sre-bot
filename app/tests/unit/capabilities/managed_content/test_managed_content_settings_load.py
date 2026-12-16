"""Unit tests for loading the managed-content slice from the [managed_content] table.

Each test installs a base and a local file from tmp_path with every MANAGED_CONTENT variable
removed and the .env file disabled, so it observes only the values it writes. The table names
default to the provisioned tables and write_attempts is bounded at load.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from capabilities.managed_content.settings import ManagedContentSettings, get_managed_content_settings
from contracts.configuration import ConfigurationError, install_configuration_files
from server.configuration.loader import TomlConfigurationFiles

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _managed_content_env_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove MANAGED_CONTENT variables, disable the .env file and clear the cached provider."""
    monkeypatch.setitem(ManagedContentSettings.model_config, "env_file", None)
    for key in tuple(os.environ):
        if key.upper().startswith("MANAGED_CONTENT_"):
            monkeypatch.delenv(key, raising=False)
    get_managed_content_settings.cache_clear()
    yield
    get_managed_content_settings.cache_clear()


def _install(tmp_path: Path, base: str = "[managed_content]\n") -> None:
    (tmp_path / "base.toml").write_text(base, encoding="utf-8")
    (tmp_path / "local.toml").write_text("", encoding="utf-8")
    install_configuration_files(
        TomlConfigurationFiles(environment="local", paths=(tmp_path / "base.toml", tmp_path / "local.toml"))
    )


def test_defaults_name_the_two_provisioned_tables(tmp_path: Path) -> None:
    """Without keys, the versioned and expiring tables are the ones terraform provisions."""
    _install(tmp_path)

    settings = ManagedContentSettings()

    assert settings.versioned_table_name == "sre_bot_managed_content"
    assert settings.expiring_table_name == "sre_bot_managed_content_expiring"
    assert settings.write_attempts == 3


def test_each_table_is_named_by_its_own_key(tmp_path: Path) -> None:
    """The two keys are independent, so a deployment can rename either table."""
    _install(tmp_path, '[managed_content]\nversioned_table_name = "v"\nexpiring_table_name = "e"\n')

    settings = ManagedContentSettings()

    assert (settings.versioned_table_name, settings.expiring_table_name) == ("v", "e")


@pytest.mark.parametrize("attempts", [0, 11])
def test_write_attempts_is_bounded(tmp_path: Path, attempts: int) -> None:
    """At least one attempt and at most ten."""
    _install(tmp_path, f"[managed_content]\nwrite_attempts = {attempts}\n")

    with pytest.raises((ConfigurationError, ValueError)):
        ManagedContentSettings()
