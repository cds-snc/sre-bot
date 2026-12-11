"""Cloud accounts capability: which accounts of the organisation sit under a set of account groups.

Holds the package's hookimpls, register_requirements first. Registration is
startup-driven and side effect free at import time: only decorated hookimpls
are defined here (decisions/plugins.md).
"""

from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement


@hookimpl
def register_requirements() -> list[Requirement]:
    """Declare each vendor or capability capabilities.cloud_accounts cannot run without; none, it reports unavailable instead."""
    return []
