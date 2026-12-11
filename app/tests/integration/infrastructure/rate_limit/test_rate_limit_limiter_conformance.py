"""Shared Protocol-conformance suite for RateLimiter implementations.

Parametrized across the in-memory fake, the Valkey adapter on the limits memory
storage, and the Valkey adapter on a real Valkey server (skipped when
RATE_LIMIT_STORE_TEST_URI is unset). Every store is held to the same moving-window
contract: a key is allowed up to the policy's amount and then refused with a
positive retry-after, keys and scopes count apart, and two limiters on one store
enforce one combined limit, also when their acquisitions run concurrently. A healthy store never marks a decision degraded.
"""

import asyncio

import pytest

from contracts.security import RatePolicy

pytestmark = pytest.mark.integration

POLICY = RatePolicy(amount=3, per_seconds=60, scope="conformance")


class TestRateLimiterConformance:
    """Runs against every RateLimiter implementation via the `rate_limiter` fixture."""

    async def test_allows_up_to_the_amount_then_refuses_with_retry_after(self, rate_limiter):
        decisions = [await rate_limiter.acquire(POLICY, ("address", "192.0.2.1")) for _ in range(4)]

        assert [decision.allowed for decision in decisions] == [True, True, True, False]
        assert all(decision.retry_after_seconds == 0 for decision in decisions[:3])
        assert 0 < decisions[3].retry_after_seconds <= POLICY.per_seconds
        assert not any(decision.degraded for decision in decisions)

    async def test_keys_count_apart(self, rate_limiter):
        for _ in range(POLICY.amount):
            await rate_limiter.acquire(POLICY, ("address", "192.0.2.1"))

        decision = await rate_limiter.acquire(POLICY, ("address", "192.0.2.2"))

        assert decision.allowed

    async def test_scopes_count_apart(self, rate_limiter):
        for _ in range(POLICY.amount):
            await rate_limiter.acquire(POLICY, ("address", "192.0.2.1"))

        decision = await rate_limiter.acquire(RatePolicy(amount=3, per_seconds=60, scope="other"), ("address", "192.0.2.1"))

        assert decision.allowed

    async def test_key_parts_with_separators_do_not_collide(self, rate_limiter):
        for _ in range(POLICY.amount):
            await rate_limiter.acquire(POLICY, ("user", "https://issuer.example/a", "b"))

        decision = await rate_limiter.acquire(POLICY, ("user", "https://issuer.example", "a/b"))

        assert decision.allowed

    async def test_two_limiters_on_one_store_enforce_one_combined_limit(self, rate_limiter_and_sibling):
        first, sibling = rate_limiter_and_sibling
        second = await sibling()
        key = ("address", "198.51.100.7")

        decisions = [await limiter.acquire(POLICY, key) for limiter in (first, second, first, second)]

        assert [decision.allowed for decision in decisions] == [True, True, True, False]

    async def test_concurrent_acquisitions_on_two_limiters_never_exceed_the_amount(self, rate_limiter_and_sibling):
        first, sibling = rate_limiter_and_sibling
        second = await sibling()
        key = ("address", "198.51.100.8")

        decisions = await asyncio.gather(*(limiter.acquire(POLICY, key) for limiter in (first, second) * 4))

        assert sum(decision.allowed for decision in decisions) == POLICY.amount

    async def test_probe_reports_a_healthy_store(self, rate_limiter):
        assert await rate_limiter.probe() is True
