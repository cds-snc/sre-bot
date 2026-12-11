"""Rate-limiter hosting contract: the policy a caller is counted against and the decision it gets.

The host provides one RateLimiter on a store shared by every replica, so a limit
holds across the deployment rather than per process. Keys are tuples of opaque
parts the caller chooses (an address, or a principal's kind, issuer and subject);
the limiter joins them without ambiguity, so a separator inside a part never makes
two keys meet. The store holds counters only, never a request, a token or a
caller's data.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RatePolicy:
    """At most ``amount`` acquisitions per key in any ``per_seconds`` window.

    ``scope`` names the limit, so two policies on the same key count apart.
    """

    amount: int
    per_seconds: int
    scope: str


@dataclass(frozen=True)
class RateDecision:
    """The answer to one acquisition.

    ``retry_after_seconds`` is the whole seconds until the key may be acquired
    again when refused, 0 when allowed. ``degraded`` says the store could not be
    asked and the acquisition was allowed without counting it.
    """

    allowed: bool
    retry_after_seconds: int = 0
    degraded: bool = False


class RateLimiter(Protocol):
    """Counts acquisitions per key against a policy on a store shared across replicas."""

    async def acquire(self, policy: RatePolicy, key: tuple[str, ...]) -> RateDecision:
        """Count one acquisition of key under policy and say whether it is allowed.

        Never raises for a store failure: the acquisition is allowed and the decision
        is marked degraded.
        """
        ...

    async def probe(self) -> bool:
        """Exercise the store once, as an acquisition would, and say whether it answered."""
        ...

    async def aclose(self) -> None:
        """Release the store's connections; the limiter is not used afterwards."""
        ...
