"""The in-memory limiter forgets a key once its window has emptied, and keeps one that has not.

A hand-moved clock and an injected windows mapping make the kept keys visible.
"""

from typing import Any

import pytest

from contracts.security import RatePolicy
from infrastructure.rate_limit.in_memory import InMemoryRateLimiter

pytestmark = pytest.mark.unit


async def test_emptied_windows_are_dropped_and_live_ones_kept() -> None:
    now = [1000.0]
    windows: dict[tuple[str, ...], Any] = {}
    limiter = InMemoryRateLimiter(clock=lambda: now[0], windows=windows)
    minute, hour = RatePolicy(1, 60, "minute"), RatePolicy(1, 3600, "hour")
    for number in range(100):
        await limiter.acquire(minute, (f"192.0.2.{number}",))
    await limiter.acquire(hour, ("192.0.2.1",))

    now[0] += 61
    await limiter.acquire(minute, ("198.51.100.1",))

    assert set(windows) == {("hour", "192.0.2.1"), ("minute", "198.51.100.1")}
    assert (await limiter.acquire(hour, ("192.0.2.1",))).allowed is False
