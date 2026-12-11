"""The Valkey adapter writes its counters only under its configured key prefix.

Runs against the real Valkey server named by RATE_LIMIT_STORE_TEST_URI (skipped
when unset): the production user's ACL admits only keys under the prefix, so a
counter written anywhere else would be refused there. After two acquisitions the
server is scanned for every key, read with a plain Valkey client.
"""

import pytest
import valkey.asyncio

from contracts.security import RatePolicy
from infrastructure.rate_limit.valkey import ValkeyRateLimiter
from tests.integration.infrastructure.rate_limit.conftest import real_store_uri, store_settings

pytestmark = pytest.mark.integration


def _plain_client(uri: str) -> valkey.asyncio.Valkey | valkey.asyncio.ValkeyCluster:
    if uri.startswith("async+valkey+cluster://"):
        cluster: valkey.asyncio.ValkeyCluster = valkey.asyncio.ValkeyCluster.from_url(
            uri.replace("async+valkey+cluster://", "valkey://", 1)
        )
        return cluster
    single: valkey.asyncio.Valkey = valkey.asyncio.from_url(uri.removeprefix("async+"))
    return single


async def test_counters_are_written_under_the_key_prefix_only(key_prefix):
    uri = real_store_uri()
    limiter = ValkeyRateLimiter(store_settings(uri, key_prefix))
    client = _plain_client(uri)
    try:
        await limiter.acquire(RatePolicy(amount=5, per_seconds=60, scope="prefix"), ("address", "192.0.2.9"))
        await limiter.acquire(RatePolicy(amount=5, per_seconds=60, scope="prefix"), ("address", "192.0.2.10"))

        keys = [key.decode() async for key in client.scan_iter(match=f"*{key_prefix}*")]
    finally:
        await limiter.aclose()
        await client.aclose()

    assert len(keys) == 2
    assert all(key.startswith(f"{key_prefix}:") for key in keys)
