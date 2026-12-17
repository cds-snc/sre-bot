"""Unit tests for loading the people slice from the [people] table.

Each test installs a base and a local file from tmp_path with every PEOPLE variable removed and
the .env file disabled, so it observes only the values it writes. The table name defaults to the
provisioned table and the merge-hop bound is checked at load.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from capabilities.people.settings import PeopleSettings, get_people_settings
from contracts.configuration import ConfigurationError, install_configuration_files
from server.configuration.loader import TomlConfigurationFiles

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _people_env_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove PEOPLE variables, disable the .env file and clear the cached provider."""
    monkeypatch.setitem(PeopleSettings.model_config, "env_file", None)
    for key in tuple(os.environ):
        if key.upper().startswith("PEOPLE_"):
            monkeypatch.delenv(key, raising=False)
    get_people_settings.cache_clear()
    yield
    get_people_settings.cache_clear()


def _install(tmp_path: Path, base: str = "[people]\n") -> None:
    (tmp_path / "base.toml").write_text(base, encoding="utf-8")
    (tmp_path / "local.toml").write_text("", encoding="utf-8")
    install_configuration_files(
        TomlConfigurationFiles(environment="local", paths=(tmp_path / "base.toml", tmp_path / "local.toml"))
    )


def test_defaults_name_the_provisioned_table_and_follow_five_merges(tmp_path: Path) -> None:
    """Without keys, the table is the one terraform provisions and a lookup follows up to five tombstones."""
    _install(tmp_path)

    settings = PeopleSettings()

    assert settings.table_name == "sre_bot_people"
    assert settings.max_merge_hops == 5


@pytest.mark.parametrize("hops", [0, 21])
def test_a_merge_hop_bound_outside_one_to_twenty_is_refused(tmp_path: Path, hops: int) -> None:
    """The bound is at least one tombstone and at most twenty."""
    _install(tmp_path, f"[people]\nmax_merge_hops = {hops}\n")

    with pytest.raises(ConfigurationError):
        PeopleSettings()
