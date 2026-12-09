"""Unit tests that the capability is installed as a plugin, with its admin routes and permission.

The entry point is read from the installed distribution metadata, as boot reads it; the
plugin module is checked for the hookimpls it defines and the permission it declares.
"""

import importlib.metadata

import pytest

from capabilities.webhooks import plugin
from contracts.plugins.namespace import PLUGIN_NAMESPACE
from contracts.security import Permission, PermissionAction, PermissionLevel

pytestmark = pytest.mark.unit


def test_the_entry_point_names_the_plugin_module() -> None:
    (entry_point,) = (entry for entry in importlib.metadata.entry_points(group=PLUGIN_NAMESPACE) if entry.name == "webhooks")

    assert entry_point.value == "capabilities.webhooks.plugin"
    assert entry_point.load() is plugin


def test_the_plugin_requires_nothing_and_registers_no_slack_command() -> None:
    assert plugin.register_requirements() == []
    assert hasattr(plugin, "register_routes")
    assert not hasattr(plugin, "register_slack_commands")


def test_the_plugin_declares_webhooks_admin_as_an_unprivileged_role_write() -> None:
    assert plugin.register_permissions() == [
        Permission("webhooks.admin", PermissionLevel.ROLE, PermissionAction.WRITE, privileged=False)
    ]
