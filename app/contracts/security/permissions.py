"""Permissions: what a plugin declares a caller may be allowed to do (decisions/authorization.md).

A permission id names an action on a resource in lowercase dotted segments, such
as ``webhooks.admin`` or ``incident.declare``. Its first segment is the first
segment of the declaring plugin's entry-point name, so a plugin declares only in
its own namespace. An id never names a scope (which team, which incident: an
object check in the service) or a level. Plugins of one root may declare the same
permission when their declarations are identical.
"""

import re
from dataclasses import dataclass
from enum import StrEnum

PERMISSION_ID_MAX_LENGTH = 100
PERMISSION_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")


class PermissionLevel(StrEnum):
    """Who a permission is granted to before any role is considered."""

    EVERYONE = "everyone"
    AUTHENTICATED = "authenticated"
    ROLE = "role"


class PermissionAction(StrEnum):
    """Whether using the permission only reads or changes state; an undeclared action is a write."""

    READ = "read"
    WRITE = "write"


def is_permission_id(value: str) -> bool:
    """Whether ``value`` follows the permission id grammar."""
    return len(value) <= PERMISSION_ID_MAX_LENGTH and PERMISSION_ID_PATTERN.fullmatch(value) is not None


@dataclass(frozen=True, slots=True)
class Permission:
    """One declared permission: its id, default level, action and whether it is privileged.

    A privileged permission is re-checked with the identity provider before every
    use, and a write is refused while the provider is unreachable, once membership
    answers are cached.
    """

    id: str
    level: PermissionLevel
    action: PermissionAction = PermissionAction.WRITE
    privileged: bool = False

    def __post_init__(self) -> None:
        if not is_permission_id(self.id):
            raise ValueError(
                f"permission id {self.id!r} must be lowercase dotted segments ([a-z][a-z0-9_]*), "
                f"at least two, at most {PERMISSION_ID_MAX_LENGTH} characters"
            )

    @property
    def root(self) -> str:
        """The namespace the id belongs to: its first segment."""
        return self.id.split(".", 1)[0]
