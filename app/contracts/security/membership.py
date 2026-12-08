"""Group membership: whether an actor's identity belongs to any of a role's identity-provider groups.

The host's authorizer is the only caller. Features and capabilities never import
this module (decisions/authorization.md: they check a permission, never a group).
Which identity of the actor is looked up is the adapter's business, so moving it
from the display email to a linked person changes the adapter only.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from contracts.operations.result import OperationResult
from contracts.security.actor import ActorReference


class IdentityProviderKind(StrEnum):
    """The identity providers a group reference may name."""

    GOOGLE = "google"


@dataclass(frozen=True, slots=True)
class GroupReference:
    """One identity-provider group, keyed by (idp, tenant, group_id); the label is for display only."""

    idp: IdentityProviderKind
    tenant: str
    group_id: str
    label: str

    def __post_init__(self) -> None:
        if not self.tenant or not self.group_id or not self.label:
            raise ValueError("a group reference needs a tenant, a group id and a label")


class GroupMembership(Protocol):
    """Answers whether an actor is in any of the given groups."""

    async def is_member(self, actor: ActorReference, groups: Sequence[GroupReference]) -> OperationResult[bool]:
        """Return True at the first group the actor is in, False when in none.

        A provider that cannot be read answers TRANSIENT_ERROR; the caller then
        refuses rather than grant.
        """
        ...
