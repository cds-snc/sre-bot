"""Unit tests for loading the on-call slice from the [oncall] table.

Each test installs a base and a local file from tmp_path with every ONCALL variable removed and the
.env file disabled, so it observes only the values it writes. Managed overrides are off unless a
deployment turns them on, and the overrides' retention is bounded at load.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from capabilities.oncall.settings import OnCallSettings, get_oncall_settings
from contracts.configuration import ConfigurationError, install_configuration_files
from server.configuration.loader import TomlConfigurationFiles

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _oncall_env_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove ONCALL variables, disable the .env file and clear the cached provider."""
    monkeypatch.setitem(OnCallSettings.model_config, "env_file", None)
    for key in tuple(os.environ):
        if key.upper().startswith("ONCALL__"):
            monkeypatch.delenv(key, raising=False)
    get_oncall_settings.cache_clear()
    yield
    get_oncall_settings.cache_clear()


def _install(tmp_path: Path, base: str = "[oncall]\n") -> None:
    (tmp_path / "base.toml").write_text(base, encoding="utf-8")
    (tmp_path / "local.toml").write_text("", encoding="utf-8")
    install_configuration_files(
        TomlConfigurationFiles(environment="local", paths=(tmp_path / "base.toml", tmp_path / "local.toml"))
    )


def test_managed_overrides_are_off_and_kept_ninety_days_by_default(tmp_path: Path) -> None:
    """Without keys, no stored override is read and an override is kept 90 days after its shift."""
    _install(tmp_path)

    settings = OnCallSettings()

    assert (settings.managed_overrides, settings.override_retention_days) == (False, 90)


def test_a_deployment_turns_managed_overrides_on(tmp_path: Path) -> None:
    """The switch is a deployment value."""
    _install(tmp_path, "[oncall]\nmanaged_overrides = true\noverride_retention_days = 30\n")

    settings = OnCallSettings()

    assert (settings.managed_overrides, settings.override_retention_days) == (True, 30)


@pytest.mark.parametrize("days", [0, 3651])
def test_override_retention_is_bounded(tmp_path: Path, days: int) -> None:
    """At least a day and at most ten years."""
    _install(tmp_path, f"[oncall]\noverride_retention_days = {days}\n")

    with pytest.raises((ConfigurationError, ValueError)):
        OnCallSettings()
