"""Unit tests that the managed content capability is installed as a shared plugin and stays inert.

The entry point is read from the installed distribution metadata, as boot reads it; its
enablement key is read from the checked-in base file, where a capability several product areas
consume sits under [plugins.shared] (decisions/plugins.md).
"""

import importlib.metadata
import tomllib

import pytest

from capabilities.managed_content import plugin
from contracts.plugins.namespace import PLUGIN_NAMESPACE
from server.configuration.loader import CONFIG_DIR

pytestmark = pytest.mark.unit


def test_the_entry_point_names_the_plugin_module() -> None:
    (entry_point,) = (
        entry for entry in importlib.metadata.entry_points(group=PLUGIN_NAMESPACE) if entry.name == "managed_content"
    )

    assert entry_point.value == "capabilities.managed_content.plugin"
    assert entry_point.load() is plugin


def test_the_enablement_key_sits_in_the_shared_table_only() -> None:
    plugins = tomllib.loads((CONFIG_DIR / "base.toml").read_text(encoding="utf-8"))["plugins"]

    assert plugins["shared"]["managed_content"] is True
    assert [area for area, keys in plugins.items() if "managed_content" in keys] == ["shared"]


def test_the_plugin_registers_no_surface_and_requires_nothing() -> None:
    assert plugin.register_requirements() == []
    assert not hasattr(plugin, "register_routes")
    assert not hasattr(plugin, "register_slack_commands")
