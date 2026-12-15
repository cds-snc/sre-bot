"""Unit tests that the ingest slice changes nothing production runs.

The webhooks plugin is enabled in every environment, so the slice stays dark while the plugin
mounts only the control plane's /api/v1/webhooks routes and its job hook registers neither the
ingress nor the sweeper. These tests mount the plugin's routes on a bare app (read from its OpenAPI
paths) and read the plugin module, and assert neither reaches the ingress router or the sweeper.
"""

import inspect
import re

import pytest
from fastapi import FastAPI

import capabilities.webhooks.plugin as plugin

pytestmark = pytest.mark.unit


def test_the_plugin_mounts_the_admin_routes_and_never_the_ingress() -> None:
    app = FastAPI()

    plugin.register_routes(app)

    paths = set(app.openapi()["paths"])
    assert paths
    assert all(path.startswith("/api/v1/webhooks") for path in paths)
    assert not any("/hook" in path for path in paths)


def test_the_plugin_module_never_imports_the_ingress_or_the_sweeper() -> None:
    source = inspect.getsource(plugin)

    assert re.search(r"entrypoints\.http\b(?!_)", source) is None
    assert "entrypoints.jobs" not in source
