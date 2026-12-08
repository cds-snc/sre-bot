"""The host collects declared permissions per plugin and refuses a malformed or conflicting one.

Throwaway plugins on a real pluggy manager return Permission values (or a wrong
type) from register_permissions. A refusal must log one CRITICAL
plugin_boot_failed naming the plugin and the hook, then raise; identical
declarations from plugins of one namespace merge into one. Role entries naming
an undeclared id log a WARNING and do not stop boot.
"""

from collections.abc import MutableMapping
from types import ModuleType
from typing import Any

import pluggy
import pytest
import structlog
import svcs
from structlog.testing import capture_logs

from contracts.plugins.hookspecs import FeatureLifecycleSpecs
from contracts.plugins.namespace import PLUGIN_NAMESPACE, hookimpl
from contracts.security import Authorizer, Permission, PermissionLevel
from server.plugins.permissions import PermissionDeclarationError, collect_permissions
from server.security.authorizer import HostAuthorizer
from server.security.permissions import initialize_authorization, warn_on_undeclared_role_permissions
from server.security.settings import RoleEntry

pytestmark = pytest.mark.unit

ADMIN = Permission("webhooks.admin", PermissionLevel.ROLE)
DECLARE = Permission("incident.declare", PermissionLevel.AUTHENTICATED)


def _plugin(*permissions: object) -> ModuleType:
    return _returning(permissions)


def _returning(value: object) -> ModuleType:
    @hookimpl
    def register_permissions() -> object:
        return value

    plugin = ModuleType("fake_plugin")
    plugin.register_permissions = register_permissions  # type: ignore[attr-defined]
    return plugin


def _manager(**plugins: ModuleType) -> pluggy.PluginManager:
    pm = pluggy.PluginManager(PLUGIN_NAMESPACE)
    pm.add_hookspecs(FeatureLifecycleSpecs)
    for name, plugin in plugins.items():
        pm.register(plugin, name=name.replace("__", "."))
    return pm


def _collect(pm: pluggy.PluginManager) -> tuple[dict[str, Permission] | None, list[MutableMapping[str, Any]]]:
    with capture_logs() as events:
        try:
            return collect_permissions(pm, structlog.get_logger()), events
        except PermissionDeclarationError:
            return None, events


def test_each_plugin_declares_in_its_own_namespace() -> None:
    permissions, events = _collect(_manager(webhooks=_plugin(ADMIN), incident__response=_plugin(DECLARE)))

    assert permissions == {"webhooks.admin": ADMIN, "incident.declare": DECLARE}
    assert [event["event"] for event in events] == ["permissions_collected"]


def test_identical_declarations_from_one_namespace_merge() -> None:
    permissions, _ = _collect(_manager(incident__response=_plugin(DECLARE), incident__scribe=_plugin(DECLARE)))

    assert permissions == {"incident.declare": DECLARE}


def test_differing_declarations_of_one_id_abort_boot_naming_both_plugins() -> None:
    differing = Permission("incident.declare", PermissionLevel.ROLE)
    pm = _manager(incident__response=_plugin(DECLARE), incident__scribe=_plugin(differing))

    with capture_logs() as events, pytest.raises(PermissionDeclarationError, match="incident.response.*incident.scribe"):
        collect_permissions(pm, structlog.get_logger())

    assert events == [
        {
            "event": "plugin_boot_failed",
            "log_level": "critical",
            "plugin": "incident.scribe",
            "phase": "register_permissions",
            "error_type": "PermissionDeclarationError",
            "setting": None,
        }
    ]


def test_an_id_outside_the_plugin_namespace_aborts_boot_naming_the_plugin() -> None:
    permissions, events = _collect(_manager(rant=_plugin(ADMIN)))

    assert permissions is None
    assert [(event["event"], event["plugin"]) for event in events] == [("plugin_boot_failed", "rant")]


def test_a_value_that_is_not_a_permission_aborts_boot_naming_the_plugin() -> None:
    permissions, events = _collect(_manager(webhooks=_plugin("webhooks.admin")))

    assert permissions is None
    assert [(event["event"], event["plugin"]) for event in events] == [("plugin_boot_failed", "webhooks")]


@pytest.mark.parametrize("returned", [ADMIN, "webhooks.admin"], ids=["bare-permission", "string"])
def test_a_result_that_is_not_a_sequence_aborts_boot_naming_the_plugin(returned: object) -> None:
    permissions, events = _collect(_manager(webhooks=_returning(returned)))

    assert permissions is None
    assert [(event["event"], event["plugin"]) for event in events] == [("plugin_boot_failed", "webhooks")]


def test_a_none_result_declares_nothing() -> None:
    permissions, _ = _collect(_manager(webhooks=_returning(None)))

    assert permissions == {}


def test_a_malformed_id_cannot_be_declared() -> None:
    with pytest.raises(ValueError, match="permission id"):
        _plugin(Permission("webhooks:admin", PermissionLevel.ROLE))


def test_a_role_naming_an_undeclared_id_is_warned_about_once() -> None:
    roles = {"operators": RoleEntry(permissions=("webhooks.admin", "talent.review"))}

    with capture_logs() as events:
        warn_on_undeclared_role_permissions(roles, {"webhooks.admin": ADMIN}, structlog.get_logger())

    assert events == [
        {
            "event": "authorization_role_permission_undeclared",
            "log_level": "warning",
            "role": "operators",
            "permission": "talent.review",
        }
    ]


async def test_initialization_registers_the_host_authorizer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("server.security.permissions.get_authorization_settings", lambda: _NoRoles())
    registry = svcs.Registry()

    initialize_authorization({ADMIN.id: ADMIN}, registry, structlog.get_logger())

    async with svcs.Container(registry) as container:
        assert isinstance(await container.aget(Authorizer), HostAuthorizer)


class _NoRoles:
    roles: dict[str, RoleEntry] = {}
