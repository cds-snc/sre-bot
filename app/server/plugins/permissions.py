"""Host collection of the permissions enabled plugins declare (decisions/authorization.md, plugins.md).

Each plugin returns ``Permission`` values from ``register_permissions``. An id must
sit in the plugin's namespace: its first segment is the first segment of the
plugin's entry-point name. Plugins of one namespace may declare the same id when
the declarations are identical; differing ones abort boot naming both plugins.
Each failure is one CRITICAL ``plugin_boot_failed`` event naming the plugin.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from contracts.security.permissions import Permission
from server.plugins.boot import call_hook_per_plugin, log_plugin_boot_failed

if TYPE_CHECKING:
    import pluggy
    from structlog.stdlib import BoundLogger

PERMISSIONS_HOOK = "register_permissions"


class PermissionDeclarationError(Exception):
    """A plugin declared a permission the host refuses; the message names the plugin and the id."""


def collect_permissions(pm: pluggy.PluginManager, logger: BoundLogger) -> dict[str, Permission]:
    """Return every enabled plugin's declared permissions by id, refusing a malformed or conflicting one.

    Raises:
        PermissionDeclarationError: after logging the plugin at fault.
    """
    declared: dict[str, Permission] = {}
    declared_by: dict[str, str] = {}
    for plugin, results in call_hook_per_plugin(pm, PERMISSIONS_HOOK, logger).items():
        namespace = plugin.split(".", 1)[0]
        # pluggy drops a None result, so a hookimpl returning None declares nothing; any other
        # non-sequence (a bare Permission, a string) is refused before it is iterated.
        for result in results:
            if not isinstance(result, list | tuple):
                not_sequence = PermissionDeclarationError(
                    f"plugin {plugin!r} returned {type(result).__name__}, not a sequence of Permission"
                )
                log_plugin_boot_failed(logger, plugin=plugin, phase=PERMISSIONS_HOOK, error=not_sequence)
                raise not_sequence
        for permission in (entry for result in results for entry in result):
            error = _refusal(plugin, namespace, permission, declared, declared_by)
            if error is not None:
                log_plugin_boot_failed(logger, plugin=plugin, phase=PERMISSIONS_HOOK, error=error)
                raise error
            declared[permission.id] = permission
            declared_by.setdefault(permission.id, plugin)
    logger.debug("permissions_collected", count=len(declared))
    return declared


def _refusal(
    plugin: str,
    namespace: str,
    permission: object,
    declared: Mapping[str, Permission],
    declared_by: Mapping[str, str],
) -> PermissionDeclarationError | None:
    if not isinstance(permission, Permission):
        return PermissionDeclarationError(f"plugin {plugin!r} returned {type(permission).__name__}, not a Permission")
    if permission.root != namespace:
        return PermissionDeclarationError(f"plugin {plugin!r} declared {permission.id!r} outside its namespace {namespace!r}")
    existing = declared.get(permission.id)
    if existing is not None and existing != permission:
        return PermissionDeclarationError(
            f"plugins {declared_by[permission.id]!r} and {plugin!r} declare {permission.id!r} differently"
        )
    return None
