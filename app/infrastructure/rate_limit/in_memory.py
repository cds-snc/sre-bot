"""In-memory RateLimiter: a moving window per key in one process, for tests and local runs."""

import math
import time
from collections import deque
from collections.abc import Callable

from contracts.security import RateDecision, RateLimiter, RatePolicy

type _Windows = dict[tuple[str, ...], deque[float]]


class InMemoryRateLimiter(RateLimiter):
    """Moving-window counts held in process memory; never degraded.

    Limiters made by sibling() share their counts, as replicas on one store do. An
    acquisition reads and updates its window with no await in between, so acquisitions
    on one event loop never interleave, across siblings too.
    """

    def __init__(self, *, clock: Callable[[], float] = time.time, windows: _Windows | None = None) -> None:
        self._clock = clock
        self._windows: _Windows = {} if windows is None else windows

    def sibling(self) -> InMemoryRateLimiter:
        """Another limiter counting in the same windows."""
        return InMemoryRateLimiter(clock=self._clock, windows=self._windows)

    async def acquire(self, policy: RatePolicy, key: tuple[str, ...]) -> RateDecision:
        """Count key under policy unless its window already holds the amount."""
        now = self._clock()
        window = self._windows.setdefault((policy.scope, *key), deque())
        while window and window[0] <= now - policy.per_seconds:
            window.popleft()
        if len(window) >= policy.amount:
            return RateDecision(allowed=False, retry_after_seconds=max(1, math.ceil(window[0] + policy.per_seconds - now)))
        window.append(now)
        return RateDecision(allowed=True)

    async def probe(self) -> bool:
        """The in-process store always answers."""
        return True

    async def aclose(self) -> None:
        """Nothing to release."""
