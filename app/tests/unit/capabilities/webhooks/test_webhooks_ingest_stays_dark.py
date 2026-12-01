"""Unit tests that the ingest slice changes nothing production runs.

The webhooks plugin is enabled in every environment, so the slice stays dark while the plugin
module registers no route and its one job hook registers nothing at the shipped mode. These tests
read the plugin module and assert neither reaches the new router or the sweeper.
"""

import inspect

import pytest

import capabilities.webhooks.plugin as plugin

pytestmark = pytest.mark.unit


def test_the_plugin_registers_no_route() -> None:
    hooks = {name for name, value in vars(plugin).items() if inspect.isfunction(value)}

    assert "register_routes" not in hooks


def test_the_plugin_module_never_imports_the_ingress_or_the_sweeper() -> None:
    source = inspect.getsource(plugin)

    assert "entrypoints.http" not in source
    assert "entrypoints.jobs" not in source
