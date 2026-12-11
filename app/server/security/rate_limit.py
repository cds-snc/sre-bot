"""The HTTP rate-limit policy: what each request is counted against (decisions/security.md, Rate limiting).

One dependency of the whole application reads the matched route, never a request
header, to choose the count:

- a health route: per address, on this replica's own counts, so a health check needs no store;
- the legacy webhook route: per webhook id and address, on this replica's own counts, since
  the id is the sender's credential and must not be written to the shared store;
- a route authenticating through the Authenticator: RateLimitedAuthenticator counts the token
  it is given; a request with no bearer token never reaches it, so it is counted here per address;
- any other route: per address, on the shared store.

The framework's documentation routes and unknown paths run no dependency and are not counted.
"""

from collections.abc import Iterator
from contextvars import ContextVar
from typing import Final

import svcs
from fastapi import Request
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from fastapi.security import HTTPBearer
from fastapi.security.base import SecurityBase

from contracts.http import OperationFailed
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.security import RateDecision, RateLimiter
from infrastructure.security import get_current_user
from server.security.settings import RateLimitSettings, rate_policy

# Route templates as their routers declare them, without the prefix they are mounted under.
HEALTH_PATHS: Final = frozenset({"/health", "/version"})
LEGACY_WEBHOOK_PATH: Final = "/hook/{webhook_id}"

_UNKNOWN_ADDRESS: Final = "unknown"
_caller_address: ContextVar[str] = ContextVar("rate_limit_caller_address", default=_UNKNOWN_ADDRESS)
_bearer = HTTPBearer(auto_error=False)


def caller_address() -> str:
    """The address of the request being handled, as bound by RequestRateLimit."""
    return _caller_address.get()


def rate_limited[T](decision: RateDecision) -> OperationResult[T]:
    """The result a refused acquisition answers with: a 429 problem carrying Retry-After."""
    return OperationResult.error(
        OperationStatus.PERMANENT_ERROR,
        "Caller over its rate limit",
        ErrorCode.CALLER_RATE_LIMITED,
        retry_after=decision.retry_after_seconds,
    )


class RequestRateLimit:
    """The application-wide dependency that counts each request, or leaves it to the Authenticator."""

    def __init__(self, settings: RateLimitSettings, replica_limiter: RateLimiter) -> None:
        self._anonymous = rate_policy(settings.anonymous, scope="anonymous")
        self._replica_limiter = replica_limiter
        self._health = {path: rate_policy(settings.health, scope=path) for path in HEALTH_PATHS}
        # TODO(TASK-37.5): delete with the legacy webhook route.
        self._legacy_webhook = rate_policy(settings.legacy_webhook, scope="legacy_webhook")

    async def __call__(self, request: Request) -> None:
        """Count the request, raising OperationFailed (429) when its caller is over the limit."""
        address = request.client.host if request.client else _UNKNOWN_ADDRESS
        _caller_address.set(address)
        route = request.scope.get("route")
        path = route.path if isinstance(route, APIRoute) else None

        if path in self._health:
            decision = await self._replica_limiter.acquire(self._health[path], (address,))
        elif path == LEGACY_WEBHOOK_PATH:
            key = (request.path_params["webhook_id"], address)
            decision = await self._replica_limiter.acquire(self._legacy_webhook, key)
        elif isinstance(route, APIRoute) and _asks_the_authenticator(route) and await _bearer(request) is not None:
            return
        else:
            decision = await self._shared_limiter(request).acquire(self._anonymous, (address,))
        if not decision.allowed:
            raise OperationFailed(rate_limited(decision))

    def _shared_limiter(self, request: Request) -> RateLimiter:
        try:
            registry = svcs.fastapi.get_registry(request.app)
        except LookupError:
            # The application has not started: its own counts apply rather than none.
            return self._replica_limiter
        with svcs.Container(registry) as services:
            return services.get(RateLimiter)


def _asks_the_authenticator(route: APIRoute) -> bool:
    """Whether the route declares a security scheme and leaves the token to the Authenticator."""
    calls = set(_calls(route.dependant))
    # TODO(TASK-116): get_current_user validates tokens itself; drop this once its routes use the Authenticator.
    return get_current_user not in calls and any(isinstance(call, SecurityBase) for call in calls)


def _calls(dependant: Dependant) -> Iterator[object]:
    for dependency in dependant.dependencies:
        yield dependency.call
        yield from _calls(dependency)
