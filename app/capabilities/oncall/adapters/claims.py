"""``PostClaims`` over the host's conditional-write store, failing closed (decisions/reliability.md, idempotency)."""

import asyncio

from contracts.coordination import ConditionalWriteStore, IdempotencyStore, ReadFailurePolicy
from contracts.coordination.store import ClaimResult


class StorePostClaims:
    """Claims on an ``IdempotencyStore``; the store's blocking calls run in a worker thread."""

    def __init__(self, store: ConditionalWriteStore) -> None:
        self._claims = IdempotencyStore(store, read_failure_policy=ReadFailurePolicy.FAIL_CLOSED)

    async def claim(self, key: str) -> str | None:
        """The claim token when this caller now holds ``key``."""
        outcome = await asyncio.to_thread(self._claims.claim, key)
        return outcome.claim_token if outcome.result is ClaimResult.NEW else None

    async def complete(self, key: str, claim_token: str) -> None:
        """Mark ``key`` done."""
        await asyncio.to_thread(self._claims.complete, key, {}, claim_token)

    async def release(self, key: str, claim_token: str) -> None:
        """Free ``key``."""
        await asyncio.to_thread(self._claims.release, key, claim_token)
