"""Regression tests for access plugin discovery and registration chain."""

import importlib
from unittest.mock import MagicMock

import pytest

from contracts.services import ServiceScopeOpener
from server.plugins.manager import get_plugin_manager, load_plugins
from tests.factories.incident import incident_scopes

_ACCESS_ENV_KEYS = (
    "ACCESS_CONFIG_SOURCE",
    "ACCESS_CONFIG_REF",
    "ACCESS_CONFIG_ENV_DIR_PREFIX",
    "ACCESS_CONFIG_ENV_DIR_SEPARATOR",
    "ACCESS_CONFIG_ENV_PLATFORMS_JSON",
)


@pytest.fixture(autouse=True)
def _isolate_access_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure tests do not depend on externally provided access env vars."""
    for key in _ACCESS_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


class _FakeApp:
    def __init__(self) -> None:
        self.routers: list[object] = []

    def include_router(self, router, prefix: str = "") -> None:
        _ = prefix
        self.routers.append(router)


class _FakeSlackProvider:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []
        self._service_scopes = incident_scopes()

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return self._service_scopes

    def register_command(self, command: str, **kwargs) -> None:
        self.calls.append((command, kwargs.get("parent")))

    def register_block_action(self, action_id: str, listener, **aliases) -> None:
        _ = (action_id, listener)

    def register_view_submission(self, callback_id: str, listener) -> None:
        _ = (callback_id, listener)

    def register_attachment_action(self, callback_id: str, listener, **aliases) -> None:
        _ = (callback_id, listener, aliases)

    def register_event(self, event_type: str, listener) -> None:
        _ = (event_type, listener)


def test_access_plugins_register_routes_and_slack_commands_from_interactions() -> None:
    """Access plugins should remain discoverable and register interactions endpoints."""
    get_plugin_manager.cache_clear()
    pm = get_plugin_manager()
    load_plugins(pm, (), MagicMock())

    app = _FakeApp()
    slack_provider = _FakeSlackProvider()

    pm.hook.register_routes(app=app)
    pm.hook.register_slack_commands(registrar=slack_provider)

    expected_routers = [
        importlib.import_module("packages.access.catalog.interactions.http").router,
        importlib.import_module("packages.access.request.interactions.http").router,
        importlib.import_module("packages.access.sync.interactions.http").router,
    ]

    assert all(router in app.routers for router in expected_routers)
    assert ("sync", "sre.access") in slack_provider.calls

    get_plugin_manager.cache_clear()
