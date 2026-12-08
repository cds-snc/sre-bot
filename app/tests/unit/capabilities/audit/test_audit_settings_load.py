"""Unit tests for loading the audit slice from the [audit] table.

Each test installs a base and a local file from tmp_path with every AUDIT variable removed and the
.env file disabled (the autouse isolation fixture), so it observes only the values it writes and
sets. Bounds are enforced at load, and an unknown key fails the load naming it.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from capabilities.audit.settings import AuditSettings, get_audit_settings
from contracts.configuration import ConfigurationError, ConfigurationSlice, install_configuration_files
from server.configuration.loader import CONFIG_DIR, TomlConfigurationFiles

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _audit_env_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove AUDIT variables, disable the .env file and clear the cached provider."""
    monkeypatch.setitem(AuditSettings.model_config, "env_file", None)
    for key in tuple(os.environ):
        if key.upper().startswith("AUDIT_"):
            monkeypatch.delenv(key, raising=False)
    get_audit_settings.cache_clear()
    yield
    get_audit_settings.cache_clear()


def _install(tmp_path: Path, base: str = "[audit]\n", environment: str = "") -> None:
    (tmp_path / "base.toml").write_text(base, encoding="utf-8")
    (tmp_path / "local.toml").write_text(environment, encoding="utf-8")
    install_configuration_files(
        TomlConfigurationFiles(environment="local", paths=(tmp_path / "base.toml", tmp_path / "local.toml"))
    )


def test_audit_settings_is_a_slice_on_the_audit_table() -> None:
    config = AuditSettings.model_config

    assert issubclass(AuditSettings, ConfigurationSlice)
    assert config.get("toml_table_header") == ("audit",)
    assert config.get("env_prefix") == "AUDIT__"


def test_the_defaults_are_the_terraform_table_90_days_and_a_500_character_reason(tmp_path: Path) -> None:
    _install(tmp_path)

    settings = AuditSettings()

    assert (settings.table_name, settings.retention_days, settings.reason_max_chars) == ("sre_bot_audit_trail", 90, 500)


def test_the_checked_in_base_file_sets_the_defaults() -> None:
    install_configuration_files(TomlConfigurationFiles(environment="local", paths=(CONFIG_DIR / "base.toml",)))

    settings = AuditSettings()

    assert (settings.table_name, settings.retention_days, settings.reason_max_chars) == ("sre_bot_audit_trail", 90, 500)


def test_a_file_sets_each_key(tmp_path: Path) -> None:
    _install(tmp_path, environment='[audit]\ntable_name = "audit_elsewhere"\nretention_days = 30\nreason_max_chars = 200\n')

    settings = AuditSettings()

    assert (settings.table_name, settings.retention_days, settings.reason_max_chars) == ("audit_elsewhere", 30, 200)


def test_the_prefixed_environment_name_overrides_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(tmp_path, environment='[audit]\ntable_name = "from_file"\n')
    monkeypatch.setenv("AUDIT__TABLE_NAME", "from_env")

    assert AuditSettings().table_name == "from_env"


@pytest.mark.parametrize(
    "line", ['table_name = ""', "retention_days = 0", "retention_days = 3651", "reason_max_chars = 0", "reason_max_chars = 2001"]
)
def test_a_value_out_of_bounds_fails_the_load(tmp_path: Path, line: str) -> None:
    _install(tmp_path, environment=f"[audit]\n{line}\n")

    with pytest.raises(ConfigurationError):
        AuditSettings()


@pytest.mark.parametrize("key", ["audit_table_name", "table"])
def test_an_unknown_key_in_a_file_fails_the_load_naming_it(tmp_path: Path, key: str) -> None:
    """The former field name is an unknown key too, so a stale file cannot set it silently."""
    _install(tmp_path, base=f'[audit]\n{key} = "x"\n')

    with pytest.raises(ConfigurationError, match=key):
        AuditSettings()


def test_the_provider_is_cached() -> None:
    assert get_audit_settings() is get_audit_settings()
