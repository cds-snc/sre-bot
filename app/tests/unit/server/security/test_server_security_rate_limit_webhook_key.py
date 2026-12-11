"""The legacy webhook route is counted on the replica, and its id, a credential, never reaches the shared store.

A bare app carries the dependency and a route with the legacy template, mounted at
both of its prefixes. The shared limiter records every key it is asked about.
"""

import pytest
import svcs
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from contracts.security import RateDecision, RateLimiter, RatePolicy
from infrastructure.rate_limit.in_memory import InMemoryRateLimiter
from server.problems import install_problem_handler
from server.security.rate_limit import RequestRateLimit
from server.security.settings import RateLimitSettings

pytestmark = pytest.mark.unit


class _RecordingLimiter:
    def __init__(self) -> None:
        self.keys: list[tuple[str, ...]] = []

    async def acquire(self, policy: RatePolicy, key: tuple[str, ...]) -> RateDecision:
        del policy
        self.keys.append(key)
        return RateDecision(allowed=True)


def test_the_webhook_id_is_counted_on_the_replica_only() -> None:
    shared = _RecordingLimiter()
    registry = svcs.Registry()
    registry.register_value(RateLimiter, shared)
    limit = RequestRateLimit(RateLimitSettings(legacy_webhook="2/minute"), InMemoryRateLimiter())
    app = FastAPI(dependencies=[Depends(limit)])
    app.state.svcs_registry = registry
    install_problem_handler(app)
    router = APIRouter()

    @router.post("/hook/{webhook_id}")
    async def hook(webhook_id: str) -> dict[str, str]:
        return {"id": webhook_id}

    @app.get("/public")
    async def public() -> None: ...

    app.include_router(router)
    app.include_router(router, prefix="/api/v1")
    client = TestClient(app, client=("192.0.2.1", 50000))

    statuses = [client.post(path).status_code for path in ("/hook/a", "/api/v1/hook/a", "/hook/a", "/hook/b")]
    client.get("/public")

    assert statuses == [200, 200, 429, 200]
    assert shared.keys == [("192.0.2.1",)]
