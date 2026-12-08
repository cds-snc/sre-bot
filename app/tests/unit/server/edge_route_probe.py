"""Print every route the application can mount, with every installed plugin's routes included.

Run as a subprocess by test_server_edge_allow_list_routes: the inventory needs a fresh
interpreter, since plugin modules register their routers on import-free hookimpls but the
test process has already imported and patched parts of the tree. The app is built by the real
create_app on the ci configuration, then a new plugin manager loads every entry point of the
plugin namespace, enabled or not, and calls each register_routes hookimpl on that app. No
lifespan runs. The rows are printed on one line after a marker.

A route counts as authenticated when dependant_authenticates says so: its tree
holds get_current_user, or a dependency returning ActorReference with an
HTTPBearer scheme under it (the Authenticator contract's route pattern). The
probe and its unit test share that rule.
"""

import json
import typing
from collections.abc import Callable
from typing import Any

import pluggy
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.security import HTTPBearer
from starlette.routing import Route

from contracts.plugins.hookspecs import FeatureLifecycleSpecs
from contracts.plugins.namespace import PLUGIN_NAMESPACE
from contracts.security import ActorReference
from infrastructure.security import get_current_user
from server.server import create_app

MARKER = "EDGE_ROUTE_ROWS="


def _calls(dependant: Dependant) -> set[Callable[..., Any]]:
    found: set[Callable[..., Any]] = set()
    for dependency in dependant.dependencies:
        if dependency.call is not None:
            found.add(dependency.call)
        found |= _calls(dependency)
    return found


def _returns_actor(call: Callable[..., Any]) -> bool:
    try:
        return typing.get_type_hints(call).get("return") is ActorReference
    except TypeError, NameError:
        return False


def _reads_a_bearer_actor(dependant: Dependant) -> bool:
    """A dependency returning ActorReference whose own tree reads an HTTPBearer credential."""
    for dependency in dependant.dependencies:
        if (
            dependency.call is not None
            and _returns_actor(dependency.call)
            and any(isinstance(call, HTTPBearer) for call in _calls(dependency))
        ):
            return True
        if _reads_a_bearer_actor(dependency):
            return True
    return False


def dependant_authenticates(dependant: Dependant) -> bool:
    """Whether a route's dependency tree authenticates its caller."""
    return get_current_user in _calls(dependant) or _reads_a_bearer_actor(dependant)


def main() -> None:
    app = create_app()
    pm = pluggy.PluginManager(PLUGIN_NAMESPACE)
    pm.add_hookspecs(FeatureLifecycleSpecs)
    pm.load_setuptools_entrypoints(PLUGIN_NAMESPACE)
    for plugin in pm.get_plugins():
        register = getattr(plugin, "register_routes", None)
        if register is not None:
            register(app=app)
    plugins = sorted(name for name, _ in pm.list_name_plugin())
    rows: list[dict[str, object]] = []
    for context in iter_route_contexts(app.routes):
        route = context.original_route
        if isinstance(route, APIRoute):
            kind = "api"
            authenticated = dependant_authenticates(context.dependant)
        elif type(route) is Route:
            kind = "route"
            authenticated = False
        else:
            kind = type(route).__name__
            authenticated = False
        rows.append(
            {"path": context.path, "methods": sorted(context.methods or []), "kind": kind, "authenticated": authenticated}
        )
    print(MARKER + json.dumps({"plugins": plugins, "routes": rows}))


if __name__ == "__main__":
    main()
