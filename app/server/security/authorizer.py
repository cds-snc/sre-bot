"""The host Authorizer: deny by default over the declared permissions and the [authorization] roles.

A permission's level decides first: everyone grants anyone; authenticated grants
any user actor (every authenticated person counts as active until people are
resolved); otherwise a role must grant it. Roles granting the permission are tried
in configured order: a machine actor matches a role's machine principals by
(issuer, subject), a user actor asks group membership for the role's groups, and
the first yes wins. Without a membership reader no group matches.

Each decision is one ``authorization_decision`` event on the security audit
logger. It names the actor by kind, issuer and subject, never the email. Nothing
is cached yet, so every decision is checked and expires when it is made.
"""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime

import structlog

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security.actor import ActorKind, ActorReference
from contracts.security.membership import GroupMembership
from contracts.security.permissions import Permission, PermissionLevel
from server.security.settings import RoleEntry

SECURITY_AUDIT_LOGGER = "security_audit"
DECISION_EVENT = "authorization_decision"
DECISION_SOURCE = "checked"


def _now() -> datetime:
    return datetime.now(UTC)


class HostAuthorizer:
    """Authorizer over the collected permissions and the configured roles."""

    def __init__(
        self,
        permissions: Mapping[str, Permission],
        roles: Mapping[str, RoleEntry],
        membership: GroupMembership | None,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._permissions = dict(permissions)
        self._roles = dict(roles)
        self._membership = membership
        self._clock = clock
        self._audit = structlog.get_logger(SECURITY_AUDIT_LOGGER)

    async def require(self, actor: ActorReference | None, permission_id: str) -> OperationResult[None]:
        """Return success when the actor holds the permission; see the Authorizer contract for refusals."""
        permission = self._permissions.get(permission_id)
        if permission is None:
            return self._denied(actor, permission_id, None, "undeclared")
        if permission.level is PermissionLevel.EVERYONE:
            return self._granted(actor, permission, None)
        if actor is None:
            self._log(actor, permission_id, permission.level, "denied", "credentials_missing", None)
            return OperationResult.error(
                OperationStatus.UNAUTHORIZED,
                f"No caller for permission {permission_id}",
                ErrorCode.CREDENTIALS_MISSING,
            )
        if permission.level is PermissionLevel.AUTHENTICATED and actor.kind is ActorKind.USER:
            return self._granted(actor, permission, None)
        return await self._by_role(actor, permission)

    async def _by_role(self, actor: ActorReference, permission: Permission) -> OperationResult[None]:
        unavailable = False
        for name, role in self._roles.items():
            if permission.id not in role.permissions:
                continue
            if actor.kind is ActorKind.MACHINE:
                if any((p.issuer, p.subject) == (actor.issuer, actor.subject) for p in role.machine_principals):
                    return self._granted(actor, permission, name)
                continue
            if self._membership is None or not role.groups:
                continue
            answer = await self._membership.is_member(actor, [group.reference() for group in role.groups])
            if not answer.is_success:
                unavailable = True
            elif answer.data:
                return self._granted(actor, permission, name)
        if unavailable:
            self._log(actor, permission.id, permission.level, "unavailable", "membership_unavailable", None)
            return OperationResult.transient_error(f"Group membership unreadable for permission {permission.id}")
        return self._denied(actor, permission.id, permission.level, "not_granted")

    def _granted(self, actor: ActorReference | None, permission: Permission, role: str | None) -> OperationResult[None]:
        self._log(actor, permission.id, permission.level, "granted", None, role)
        return OperationResult.success(None)

    def _denied(
        self, actor: ActorReference | None, permission_id: str, level: PermissionLevel | None, reason: str
    ) -> OperationResult[None]:
        self._log(actor, permission_id, level, "denied", reason, None)
        return OperationResult.error(
            OperationStatus.UNAUTHORIZED, f"Permission {permission_id} not granted", ErrorCode.PERMISSION_DENIED
        )

    def _log(
        self,
        actor: ActorReference | None,
        permission_id: str,
        level: PermissionLevel | None,
        outcome: str,
        reason: str | None,
        role: str | None,
    ) -> None:
        decided_at = self._clock().isoformat()
        log = self._audit.warning if outcome == "unavailable" else self._audit.info
        log(
            DECISION_EVENT,
            permission=permission_id,
            outcome=outcome,
            reason=reason,
            level=level.value if level is not None else None,
            role=role,
            actor_kind=actor.kind.value if actor is not None else None,
            actor_issuer=actor.issuer if actor is not None else None,
            actor_subject=actor.subject if actor is not None else None,
            decided_at=decided_at,
            source=DECISION_SOURCE,
            expires_at=decided_at,
        )
