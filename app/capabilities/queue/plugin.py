"""Queue capability: the operator control plane of the work queue, for SRE operators.

Holds the package's hookimpls, register_requirements first. Registration is
startup-driven and side effect free at import time: only decorated hookimpls
are defined here (decisions/plugins.md).
"""

from fastapi import FastAPI

from capabilities.queue.api import ADMIN_PERMISSION
from capabilities.queue.entrypoints.http_admin import router as admin_router
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.security import Permission, PermissionAction, PermissionLevel


@hookimpl
def register_requirements() -> list[Requirement]:
    """Declare each vendor or capability capabilities.queue cannot run without; none yet."""
    return []


@hookimpl
def register_permissions() -> list[Permission]:
    """``queue.admin``: replay the dead-letter queue; granted to a role in a deployment file."""
    return [Permission(ADMIN_PERMISSION, PermissionLevel.ROLE, PermissionAction.WRITE, privileged=False)]


@hookimpl
def register_routes(app: FastAPI) -> None:
    """Mount the queue's operator routes under /api/v1/admin/queue."""
    app.include_router(admin_router)
