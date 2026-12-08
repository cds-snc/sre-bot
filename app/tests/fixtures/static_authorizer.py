"""A static Authorizer for route tests: grants only the (actor, permission) pairs it is given."""

from collections.abc import Iterable

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorReference


class StaticAuthorizer:
    """Grants each listed (actor, permission id) pair; refuses everything else, deny by default.

    No actor is refused as CREDENTIALS_MISSING, any other refusal is PERMISSION_DENIED.
    """

    def __init__(self, grants: Iterable[tuple[ActorReference, str]] = ()) -> None:
        self._grants = {(actor.identity, permission_id) for actor, permission_id in grants}

    async def require(self, actor: ActorReference | None, permission_id: str) -> OperationResult[None]:
        if actor is None:
            return OperationResult.error(OperationStatus.UNAUTHORIZED, "No caller", ErrorCode.CREDENTIALS_MISSING)
        if (actor.identity, permission_id) in self._grants:
            return OperationResult.success(None)
        return OperationResult.error(OperationStatus.UNAUTHORIZED, "Not granted", ErrorCode.PERMISSION_DENIED)
