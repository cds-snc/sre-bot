"""The host Authorizer's registration over the collected permissions and the [authorization] roles."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from contracts.security.authorizer import Authorizer
from contracts.security.permissions import Permission
from server.security.authorizer import HostAuthorizer
from server.security.settings import RoleEntry, get_authorization_settings

if TYPE_CHECKING:
    import svcs
    from structlog.stdlib import BoundLogger


def warn_on_undeclared_role_permissions(
    roles: Mapping[str, RoleEntry], permissions: Mapping[str, Permission], logger: BoundLogger
) -> None:
    """Log one WARNING per role permission no enabled plugin declared; such a grant grants nothing.

    A disabled plugin's permission is a legitimate entry, so this does not stop boot.
    """
    for role, entry in roles.items():
        for permission in entry.permissions:
            if permission not in permissions:
                logger.warning("authorization_role_permission_undeclared", role=role, permission=permission)


def initialize_authorization(permissions: Mapping[str, Permission], registry: svcs.Registry, logger: BoundLogger) -> None:
    """Register the host Authorizer over the declared permissions and the [authorization] roles."""
    roles = get_authorization_settings().roles
    warn_on_undeclared_role_permissions(roles, permissions, logger)
    # TODO(TASK-131.2): pass the Directory membership adapter; until then no group grants a role.
    registry.register_value(Authorizer, HostAuthorizer(permissions, roles, membership=None))
