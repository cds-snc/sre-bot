"""Every read of an incident goes through the visibility policy (decisions/incident-coordination.md).

The test scans the application's source for each use of a store method that returns incident
data and compares it with the list below, where each entry says why the read is allowed. A new
read path fails until it is either routed through ``find_incident_for_conversation`` or
``features/incident/response/service/read.py`` (which call the policy), or added here with its reason.
A second test holds the list of read methods to the stores' Protocols, so a method added to
one of them has to be classified too. Nothing is stubbed: only source text is read.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from features.incident import core
from features.incident.core.store import IncidentStore, StatusUpdateStore

pytestmark = pytest.mark.unit

_APP = Path(core.__file__).parents[3]
_SCANNED = ("api", "capabilities", "features", "modules", "packages", "server")
# The stores themselves: the methods are defined here, not used to show an incident.
_STORES = ("features/incident/core/store.py", "features/incident/core/adapters/", "features/incident/core/legacy_upgrade.py")

_READS = {
    "find_by_conversation",
    "get",
    "latest",
    "list_bindings",
    "list_for_incident",
    "list_open",
    "list_open_page",
    "read_all",
    "read_security_flag",
}
_WRITES = {
    "append",
    "attach_conversation",
    "create",
    "replace_reference",
    "set_binding_card",
    "set_reference",
    "set_roles",
    "set_status",
    "transition",
    "update_fields",
}

# ``get`` and ``latest`` are common names: awaited on one of these receivers they read no incident.
_OTHER_RECEIVERS = {"client", "scheduler"}
_COMMON_NAMES = {"get", "latest"}
_STORE_RECEIVERS = {"incidents", "incident_store", "store", "updates"}

_POLICY = "decided by can_view, or by the conversation the command was run in"
_FOUND_FIRST = "the incident was found from the conversation first"
_OWN_VIEW = "the id comes from a view the bot opened in the incident's conversation, and Slack signs the request"
_NOT_SHOWN = "shows the incident to nobody outside its own conversation"
_MEMBERS = "reads the member records of an incident its caller already holds, never an incident"

_ALLOWED = {
    "features/incident/core/api.py::find_incident_for_conversation::find_by_conversation": _POLICY,
    "features/incident/core/api.py::check_security_confirmation::read_security_flag": _FOUND_FIRST,
    "features/incident/response/service/read.py::get_visible::get": _POLICY,
    "features/incident/response/service/read.py::list_visible::list_open_page": _POLICY,
    "features/incident/response/service/nudge.py::nudge_stale_incidents::list_open": _NOT_SHOWN,
    "features/incident/response/service/card.py::ensure::list_bindings": _NOT_SHOWN,
    "features/incident/response/service/card.py::refresh::list_bindings": _FOUND_FIRST,
    "features/incident/response/service/card.py::_ended::list_bindings": _FOUND_FIRST,
    "features/incident/response/service/card.py::refresh::get": _FOUND_FIRST,
    "features/incident/response/service/list_rebuild.py::_run::read_all": "the list sheet, limited by who can open it",
    "features/incident/postmortem/service/schedule.py::_write_reference::get": _FOUND_FIRST,
    "features/incident/comms/service/draft.py::start_status_update_draft::list_for_incident": _FOUND_FIRST,
    "features/incident/comms/service/draft.py::save_status_update_draft::list_for_incident": _FOUND_FIRST,
    "features/incident/comms/service/draft.py::save_status_update_draft::latest": _FOUND_FIRST,
    "features/incident/comms/service/draft.py::generate_status_update_draft::list_for_incident": _FOUND_FIRST,
    "features/incident/comms/service/draft.py::_append::latest": _FOUND_FIRST,
    "features/incident/comms/service/history.py::get_status_update_overview::list_for_incident": _FOUND_FIRST,
    "features/incident/comms/service/approval.py::get_draft_for_review::list_for_incident": _OWN_VIEW,
    "features/incident/comms/service/approval.py::approve_status_update::list_for_incident": _OWN_VIEW,
    "features/incident/comms/service/approval.py::approve_status_update::latest": _OWN_VIEW,
    "features/incident/comms/service/publication.py::_read_approved::list_for_incident": _OWN_VIEW,
    "features/incident/response/service/members.py::is_member::get": _MEMBERS,
    "features/incident/response/service/members.py::roster::list_for_incident": _MEMBERS,
    "features/incident/response/service/members.py::additions::list_for_incident": _MEMBERS,
    "features/incident/response/entrypoints/slack_members.py::_shown::list_for_incident": _MEMBERS,
}


def _uses(tree: ast.AST) -> Iterator[tuple[str, str]]:
    """Yield (enclosing function, method) for each use of a read method, called or passed on."""
    awaited = {id(node.value.func) for node in ast.walk(tree) if isinstance(node, ast.Await) and isinstance(node.value, ast.Call)}

    def visit(node: ast.AST, function: str) -> Iterator[tuple[str, str]]:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            function = node.name
        if isinstance(node, ast.Attribute) and node.attr in _READS:
            receiver = getattr(node.value, "attr", getattr(node.value, "id", ""))
            common = node.attr in _COMMON_NAMES
            if not common or receiver in _STORE_RECEIVERS or (id(node) in awaited and receiver not in _OTHER_RECEIVERS):
                yield function, node.attr
        for child in ast.iter_child_nodes(node):
            yield from visit(child, function)

    return visit(tree, "<module>")


def _reads_in(source: str, path: str) -> set[str]:
    return {f"{path}::{function}::{method}" for function, method in _uses(ast.parse(source))}


def _imports_incident_core(source: str) -> bool:
    return "features.incident" in source


def test_every_incident_read_is_routed_through_the_policy_or_listed_with_its_reason() -> None:
    found: set[str] = set()
    for root in _SCANNED:
        for file in (_APP / root).rglob("*.py"):
            path = file.relative_to(_APP).as_posix()
            source = file.read_text(encoding="utf-8")
            if not path.startswith(_STORES) and _imports_incident_core(source):
                found |= _reads_in(source, path)

    assert found - _ALLOWED.keys() == set(), "a new incident read path: route it through the visibility policy"
    assert _ALLOWED.keys() - found == set(), "a listed read no longer exists: remove its entry"


@pytest.mark.parametrize(
    "line",
    [
        "await incidents.get(incident_id)",
        "asyncio.run(incidents.get(incident_id))",
        "await ports.anything.get(incident_id)",
        "await store.latest(incident_id)",
        "asyncio.to_thread(incidents.list_open)",
    ],
)
def test_the_scan_sees_a_new_read_however_it_is_written(line: str) -> None:
    assert _reads_in(f"async def leak():\n    {line}\n", "features/new.py")


@pytest.mark.parametrize("line", ["body.get('user')", "await ports.scheduler.get(meeting_id)"])
def test_the_scan_ignores_reads_that_are_not_an_incident(line: str) -> None:
    assert _reads_in(f"async def show():\n    {line}\n", "features/new.py") == set()


def test_every_store_method_is_classified_as_a_read_or_a_write() -> None:
    methods = {
        name
        for store in (IncidentStore, StatusUpdateStore)
        for name, member in vars(store).items()
        if callable(member) and name[0] != "_"
    }

    assert methods == _READS | _WRITES
