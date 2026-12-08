"""The authorizer: whether an actor may use a declared permission (decisions/authorization.md).

The host implements it; an entry point resolves it from its service container
after the Authenticator, and passes None when the request carried no credential.
Deny by default: an undeclared or ungranted permission is refused.
"""

from typing import Protocol

from contracts.operations.result import OperationResult
from contracts.security.actor import ActorReference


class Authorizer(Protocol):
    """Decides one permission for one caller."""

    async def require(self, actor: ActorReference | None, permission_id: str) -> OperationResult[None]:
        """Return success when the actor holds the permission, or why not.

        Refusals: UNAUTHORIZED with CREDENTIALS_MISSING when no actor is given
        for a permission above everyone; UNAUTHORIZED with PERMISSION_DENIED when
        the permission is undeclared or not granted; TRANSIENT_ERROR when group
        membership could not be read and no other role granted it. Each decision
        is logged by the implementation, so the caller logs no denial.
        """
        ...
