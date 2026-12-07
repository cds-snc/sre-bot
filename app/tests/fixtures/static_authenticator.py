"""A static Authenticator for route tests: known tokens resolve to fixed actors, any other is refused."""

from collections.abc import Mapping

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import ActorKind, ActorReference

FAKE_USER_TOKEN = "fake-user-token"
FAKE_USER_ACTOR = ActorReference(
    kind=ActorKind.USER,
    issuer="https://idp.test.invalid/api/auth",
    subject="user:default/fake.person",
    display_email="fake.person@example.invalid",
)


class StaticAuthenticator:
    """Resolves each known token to its actor and refuses every other token as UNAUTHENTICATED."""

    def __init__(self, actors: Mapping[str, ActorReference] | None = None) -> None:
        self._actors = dict(actors) if actors is not None else {FAKE_USER_TOKEN: FAKE_USER_ACTOR}

    async def authenticate(self, bearer_token: str) -> OperationResult[ActorReference]:
        actor = self._actors.get(bearer_token)
        if actor is None:
            return OperationResult.error(OperationStatus.UNAUTHORIZED, "Invalid token", ErrorCode.UNAUTHENTICATED)
        return OperationResult.success(actor)
