"""In-memory RateLimiter: a moving window per key in one process.

The store of tests and local runs, and in every environment the counts a replica
keeps to itself. Windows that have emptied are dropped once a minute, so callers
that never return do not accumulate.
"""

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from contracts.security import RateDecision, RateLimiter, RatePolicy

_SWEEP_SECONDS = 60


@dataclass
class _Window:
    per_seconds: int
    times: deque[float] = field(default_factory=deque)

    def drop_expired(self, now: float) -> None:
        while self.times and self.times[0] <= now - self.per_seconds:
            self.times.popleft()


type _Windows = dict[tuple[str, ...], _Window]


class InMemoryRateLimiter(RateLimiter):
    """Moving-window counts held in process memory; never degraded.

    Limiters made by sibling() share their counts, as replicas on one store do. An
    acquisition reads and updates its window with no await in between, so acquisitions
    on one event loop never interleave, across siblings too.
    """

    def __init__(self, *, clock: Callable[[], float] = time.time, windows: _Windows | None = None) -> None:
        self._clock = clock
        self._windows: _Windows = {} if windows is None else windows
        self._swept_at = clock()

    def sibling(self) -> InMemoryRateLimiter:
        """Another limiter counting in the same windows."""
        return InMemoryRateLimiter(clock=self._clock, windows=self._windows)

    async def acquire(self, policy: RatePolicy, key: tuple[str, ...]) -> RateDecision:
        """Count key under policy unless its window already holds the amount."""
        now = self._clock()
        self._sweep(now)
        window = self._windows.setdefault((policy.scope, *key), _Window(policy.per_seconds))
        window.drop_expired(now)
        if len(window.times) >= policy.amount:
            return RateDecision(allowed=False, retry_after_seconds=max(1, math.ceil(window.times[0] + policy.per_seconds - now)))
        window.times.append(now)
        return RateDecision(allowed=True)

    def _sweep(self, now: float) -> None:
        if now - self._swept_at < _SWEEP_SECONDS:
            return
        self._swept_at = now
        for key, window in list(self._windows.items()):
            window.drop_expired(now)
            if not window.times:
                del self._windows[key]

    async def probe(self) -> bool:
        """The in-process store always answers."""
        return True

    async def aclose(self) -> None:
        """Nothing to release."""
