"""The host Authorizer: deny by default over the declared permissions and the [authorization] roles.

A permission's level decides first: everyone grants anyone; authenticated grants
any user actor (every authenticated person counts as active until people are
resolved); otherwise a role must grant it. Roles granting the permission are tried
in configured order: a machine actor matches a role's machine principals by
(issuer, subject), a user actor asks group membership for the role's groups, and
the first yes wins. Without a membership reader no group matches.

A user's membership answer is kept per (identity, role) for its lifetime: a yes
for longer than a no, so a new member waits briefly and a removed one at most the
yes lifetime. A privileged permission always asks again. When the provider cannot
be read and the answer has lapsed, writes and privileged permissions are refused;
a read permission keeps a lapsed yes for the outage grace. Each unreadable role
raises one ERROR alert per grace window. The cache lives in each task, bounded,
the oldest forgotten first.

Each decision is one ``authorization_decision`` event on the security audit
logger, with its source (checked, cached or grace) and expiry. It names the actor
by kind, issuer and subject, never the email.
"""

from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security.actor import ActorKind, ActorReference
from contracts.security.membership import GroupMembership
from contracts.security.permissions import Permission, PermissionAction, PermissionLevel
from server.security.settings import RoleEntry

SECURITY_AUDIT_LOGGER = "security_audit"
DECISION_EVENT = "authorization_decision"
ALERT_EVENT = "authorization_membership_unavailable"


@dataclass(frozen=True, slots=True)
class DecisionLifetime:
    """How long membership answers are trusted, from the [authorization] slice."""

    granted_seconds: int = 900
    denied_seconds: int = 60
    grace_seconds: int = 900
    max_entries: int = 10000


@dataclass(frozen=True, slots=True)
class _Verdict:
    member: bool
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class _RoleAnswer:
    member: bool | None
    source: str
    expires_at: datetime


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
        lifetime: DecisionLifetime = DecisionLifetime(),
    ) -> None:
        self._permissions = dict(permissions)
        self._roles = dict(roles)
        self._membership = membership
        self._clock = clock
        self._lifetime = lifetime
        self._verdicts: OrderedDict[tuple[tuple[ActorKind, str, str], str], _Verdict] = OrderedDict()
        self._alerted_until: dict[str, datetime] = {}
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
        answers: list[_RoleAnswer] = []
        for name, role in self._roles.items():
            if permission.id not in role.permissions:
                continue
            if actor.kind is ActorKind.MACHINE:
                if any((p.issuer, p.subject) == (actor.issuer, actor.subject) for p in role.machine_principals):
                    return self._granted(actor, permission, name)
                continue
            if self._membership is None or not role.groups:
                continue
            answer = await self._role_answer(self._membership, actor, permission, name, role)
            if answer.member is None:
                unavailable = True
            elif answer.member:
                return self._granted(actor, permission, name, answer.source, answer.expires_at)
            else:
                answers.append(answer)
        if unavailable:
            self._log(actor, permission.id, permission.level, "unavailable", "membership_unavailable", None)
            return OperationResult.transient_error(f"Group membership unreadable for permission {permission.id}")
        if not answers:
            return self._denied(actor, permission.id, permission.level, "not_granted")
        # A no is cached only when every role's no was; it lasts until the first of them lapses.
        source = "cached" if all(answer.source == "cached" for answer in answers) else "checked"
        expires_at = min(answer.expires_at for answer in answers)
        return self._denied(actor, permission.id, permission.level, "not_granted", source, expires_at)

    async def _role_answer(
        self, membership: GroupMembership, actor: ActorReference, permission: Permission, name: str, role: RoleEntry
    ) -> _RoleAnswer:
        """The role's membership verdict for the actor: cached, checked, kept for the grace, or None when unreadable."""
        now = self._clock()
        key = (actor.identity, name)
        cached = self._verdicts.get(key)
        if cached is not None and now < cached.expires_at and not permission.privileged:
            return _RoleAnswer(cached.member, "cached", cached.expires_at)
        answer = await membership.is_member(actor, [group.reference() for group in role.groups])
        if answer.is_success and answer.data is not None:
            seconds = self._lifetime.granted_seconds if answer.data else self._lifetime.denied_seconds
            verdict = _Verdict(answer.data, now + timedelta(seconds=seconds))
            self._remember(key, verdict)
            return _RoleAnswer(verdict.member, "checked", verdict.expires_at)
        self._alert(name, now)
        if cached is not None and cached.member and self._grace_applies(permission):
            grace_ends = cached.expires_at + timedelta(seconds=self._lifetime.grace_seconds)
            if now < grace_ends:
                return _RoleAnswer(True, "grace", grace_ends)
        return _RoleAnswer(None, "checked", now)

    @staticmethod
    def _grace_applies(permission: Permission) -> bool:
        return permission.action is PermissionAction.READ and not permission.privileged

    def _remember(self, key: tuple[tuple[ActorKind, str, str], str], verdict: _Verdict) -> None:
        self._verdicts[key] = verdict
        self._verdicts.move_to_end(key)
        while len(self._verdicts) > self._lifetime.max_entries:
            self._verdicts.popitem(last=False)

    def _alert(self, role: str, now: datetime) -> None:
        """Log one ERROR per role per grace window while its membership cannot be read."""
        if now < self._alerted_until.get(role, now):
            return
        self._alerted_until[role] = now + timedelta(seconds=max(self._lifetime.grace_seconds, 1))
        self._audit.error(ALERT_EVENT, role=role)

    def _granted(
        self,
        actor: ActorReference | None,
        permission: Permission,
        role: str | None,
        source: str = "checked",
        expires_at: datetime | None = None,
    ) -> OperationResult[None]:
        self._log(actor, permission.id, permission.level, "granted", None, role, source, expires_at)
        return OperationResult.success(None)

    def _denied(
        self,
        actor: ActorReference | None,
        permission_id: str,
        level: PermissionLevel | None,
        reason: str,
        source: str = "checked",
        expires_at: datetime | None = None,
    ) -> OperationResult[None]:
        self._log(actor, permission_id, level, "denied", reason, None, source, expires_at)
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
        source: str = "checked",
        expires_at: datetime | None = None,
    ) -> None:
        now = self._clock()
        decided_at = now.isoformat()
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
            source=source,
            expires_at=(expires_at or now).isoformat(),
        )
