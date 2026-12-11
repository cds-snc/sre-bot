"""Fixtures for the RateLimiter conformance suite.

The suite runs against three stores: the in-memory fake, the Valkey adapter on the
limits library's in-process memory storage, and the Valkey adapter on a real Valkey
server named by RATE_LIMIT_STORE_TEST_URI. CI and the devcontainer run a Valkey
service and set that variable; elsewhere the real-server cases skip. Each test gets
its own key prefix, so cases never share counters on the real server.
"""

import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

import pytest

from contracts.security import RateLimiter
from infrastructure.rate_limit.in_memory import InMemoryRateLimiter
from infrastructure.rate_limit.settings import RateLimitStoreSettings
from infrastructure.rate_limit.valkey import ValkeyRateLimiter

TEST_URI_VARIABLE = "RATE_LIMIT_STORE_TEST_URI"

# Builds one more limiter on the same store as the fixture's limiter.
type SiblingFactory = Callable[[], Awaitable[RateLimiter]]


def real_store_uri() -> str:
    """The real Valkey server's URI, or skip the test when none is configured."""
    uri = os.environ.get(TEST_URI_VARIABLE, "")
    if not uri:
        pytest.skip(f"{TEST_URI_VARIABLE} is not set: no Valkey service to run against")
    return uri


def store_settings(uri: str, key_prefix: str) -> RateLimitStoreSettings:
    """Settings for a store without authentication or TLS, under its own key prefix."""
    return RateLimitStoreSettings(_env_file=None, uri=uri, key_prefix=key_prefix, timeout_seconds=2.0)


@pytest.fixture
def key_prefix() -> str:
    """A key prefix no other test uses."""
    return f"sre-bot-rl-test-{uuid.uuid4().hex[:12]}"


class _Limiters:
    """Every limiter a test built, closed together at teardown."""

    def __init__(self) -> None:
        self.built: list[RateLimiter] = []

    def add(self, limiter: RateLimiter) -> RateLimiter:
        self.built.append(limiter)
        return limiter

    async def aclose(self) -> None:
        for limiter in self.built:
            await limiter.aclose()


async def _in_memory(_: str) -> tuple[RateLimiter, SiblingFactory]:
    limiter = InMemoryRateLimiter()

    async def sibling() -> RateLimiter:
        return limiter.sibling()

    return limiter, sibling


async def _valkey_on(uri: str, key_prefix: str) -> tuple[RateLimiter, SiblingFactory]:
    settings = store_settings(uri, key_prefix)

    async def sibling() -> RateLimiter:
        return ValkeyRateLimiter(settings)

    return ValkeyRateLimiter(settings), sibling


async def _valkey_limits_memory(key_prefix: str) -> tuple[RateLimiter, SiblingFactory]:
    # The limits memory storage lives in one adapter instance, so a sibling shares it.
    limiter = ValkeyRateLimiter(store_settings("async+memory://", key_prefix))

    async def sibling() -> RateLimiter:
        return limiter

    return limiter, sibling


async def _valkey_server(key_prefix: str) -> tuple[RateLimiter, SiblingFactory]:
    return await _valkey_on(real_store_uri(), key_prefix)


# Store id -> (implementation, builder of a limiter and its sibling factory).
RATE_LIMITER_BUILDERS: dict[str, tuple[type[RateLimiter], Callable[[str], Awaitable[tuple[RateLimiter, SiblingFactory]]]]] = {
    "in_memory": (InMemoryRateLimiter, _in_memory),
    "valkey_adapter_limits_memory": (ValkeyRateLimiter, _valkey_limits_memory),
    "valkey_adapter_valkey_server": (ValkeyRateLimiter, _valkey_server),
}


@pytest.fixture
def rate_limiter_implementations() -> frozenset[type[RateLimiter]]:
    """The implementations the conformance fixtures run against, for the enrollment test."""
    return frozenset(implementation for implementation, _ in RATE_LIMITER_BUILDERS.values())


@pytest.fixture(params=list(RATE_LIMITER_BUILDERS))
async def rate_limiter_and_sibling(
    request: pytest.FixtureRequest, key_prefix: str
) -> AsyncIterator[tuple[RateLimiter, SiblingFactory]]:
    """A RateLimiter and a factory of more limiters on the same store, closed at teardown."""
    _, build = RATE_LIMITER_BUILDERS[request.param]
    limiters = _Limiters()
    limiter, sibling = await build(key_prefix)
    limiters.add(limiter)

    async def tracked_sibling() -> RateLimiter:
        return limiters.add(await sibling())

    yield limiter, tracked_sibling
    await limiters.aclose()


@pytest.fixture
def rate_limiter(rate_limiter_and_sibling: tuple[RateLimiter, SiblingFactory]) -> RateLimiter:
    """Parametrized RateLimiter: runs the conformance cases against every store."""
    return rate_limiter_and_sibling[0]
