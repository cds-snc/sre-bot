"""The authenticator: turns the bearer credential of an HTTP request into the caller's actor reference.

The host implements it; an entry point resolves it from the request's service
container. Deciding that a request carries no credential at all stays with the
entry point (an anonymous caller may still reach what everyone is allowed), so
the contract is only ever asked about a token that was sent.
"""

from typing import Protocol

from contracts.operations.result import OperationResult
from contracts.security.actor import ActorReference


class Authenticator(Protocol):
    """Resolves a presented bearer token to the actor it authenticates."""

    async def authenticate(self, bearer_token: str) -> OperationResult[ActorReference]:
        """Return the caller the token authenticates, or why it is refused.

        Success carries the actor reference. A token that is malformed, signed by
        an untrusted issuer or key, for another audience, expired, of another type
        than its issuer issues, or naming no subject of a known kind is UNAUTHORIZED
        with error code TOKEN_REFUSED; the result never says which check failed,
        and the token is never logged. A caller over its rate limit is
        PERMANENT_ERROR with CALLER_RATE_LIMITED and a retry_after. Token scopes are not checked: permissions
        are decided separately.
        """
        ...
