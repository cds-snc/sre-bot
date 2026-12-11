"""The registered Authenticator: counts every presented token (decisions/security.md, Rate limiting).

An accepted token counts on its principal, (kind, issuer, subject), so one caller
keeps one count across addresses and replicas. A refused token counts on the
caller's address, so guessing tokens is limited. Over either limit the answer is
CALLER_RATE_LIMITED, which the host renders as a 429 problem.
"""

from contracts.operations import OperationResult, OperationStatus
from contracts.security import ActorReference, Authenticator, RateLimiter
from server.security.rate_limit import caller_address, rate_limited
from server.security.settings import RateLimitSettings, rate_policy


class RateLimitedAuthenticator(Authenticator):
    """Delegates to another Authenticator and counts its answers on the shared limiter."""

    def __init__(self, authenticator: Authenticator, limiter: RateLimiter, settings: RateLimitSettings) -> None:
        self._authenticator = authenticator
        self._limiter = limiter
        self._principal = rate_policy(settings.principal, scope="principal")
        self._anonymous = rate_policy(settings.anonymous, scope="anonymous")

    async def authenticate(self, bearer_token: str) -> OperationResult[ActorReference]:
        """Return the wrapped answer, or CALLER_RATE_LIMITED when its principal or address is over the limit."""
        result = await self._authenticator.authenticate(bearer_token)
        if result.is_success and result.data is not None:
            actor = result.data
            decision = await self._limiter.acquire(self._principal, (actor.kind.value, actor.issuer, actor.subject))
        elif result.status is OperationStatus.UNAUTHORIZED:
            decision = await self._limiter.acquire(self._anonymous, (caller_address(),))
        else:
            return result
        return result if decision.allowed else rate_limited(decision)
