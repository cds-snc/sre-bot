"""The host Authorizer's registration over the collected permissions and the [authorization] roles."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from contracts.security.authorizer import Authorizer
from contracts.security.permissions import Permission
from infrastructure.directory.factory import get_directory_provider
from integrations.google_workspace.settings import get_google_workspace_settings
from server.security.authorizer import DecisionLifetime, HostAuthorizer
from server.security.directory_membership import directory_membership_for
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


def _delegated_user() -> str | None:
    tenant = get_google_workspace_settings().tenant
    return tenant.delegated_user_email if tenant is not None else None


def initialize_authorization(permissions: Mapping[str, Permission], registry: svcs.Registry, logger: BoundLogger) -> None:
    """Register the host Authorizer over the declared permissions and the [authorization] roles.

    The Directory membership is built only when a role lists groups; a group outside
    the configured Google tenant stops boot.
    """
    settings = get_authorization_settings()
    roles = settings.roles
    warn_on_undeclared_role_permissions(roles, permissions, logger)
    membership = directory_membership_for(roles, _delegated_user, get_directory_provider)
    lifetime = DecisionLifetime(
        granted_seconds=settings.decision_lifetime_seconds,
        denied_seconds=settings.denied_lifetime_seconds,
        grace_seconds=settings.outage_grace_seconds,
        max_entries=settings.verdict_cache_max_entries,
    )
    registry.register_value(Authorizer, HostAuthorizer(permissions, roles, membership, lifetime=lifetime))
    logger.debug("authorization_membership_configured", directory=membership is not None)
