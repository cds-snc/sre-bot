"""The health endpoints are limited per address on the replica's own counts, and never ask the shared store.

The real create_app serves a registry whose RateLimiter raises when used, so a
health answer proves the store is not consulted. Assertions cover the default of
50 a minute per address, the separate address, and that other requests of the
address do not use up the health count.
"""

from collections.abc import AsyncIterator, Iterator

import pytest
import svcs
from fastapi import FastAPI
from fastapi.testclient import TestClient

from contracts.http import PROBLEM_MEDIA_TYPE
from contracts.security import RateDecision, RateLimiter, RatePolicy
from server import server

pytestmark = pytest.mark.integration


class _ForbiddenStore:
    async def acquire(self, policy: RatePolicy, key: tuple[str, ...]) -> RateDecision:
        raise AssertionError("a health check must not depend on the rate-limit store")


@pytest.fixture
def app() -> FastAPI:
    application = server.create_app()
    registry = svcs.Registry()
    registry.register_value(RateLimiter, _ForbiddenStore())

    async def serve(app: FastAPI, registry: svcs.Registry) -> AsyncIterator[None]:
        del app, registry
        yield

    application.router.lifespan_context = lambda served: svcs.fastapi.lifespan(serve, registry=registry)(served)
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, client=("192.0.2.1", 50000)) as started:
        yield started


@pytest.mark.parametrize("path", ["/health", "/version"])
def test_health_endpoints_admit_fifty_a_minute_per_address(app: FastAPI, client: TestClient, path: str) -> None:
    headers = {"X-Forwarded-For": "198.51.100.10", "Authorization": "Bearer anything"}

    statuses = [client.get(path, headers=headers).status_code for _ in range(51)]

    assert statuses == [200] * 50 + [429]
    assert TestClient(app, client=("192.0.2.2", 50000)).get(path).status_code == 200


def test_health_and_version_count_apart(client: TestClient) -> None:
    for _ in range(51):
        client.get("/version")

    assert client.get("/health").status_code == 200


def test_a_refused_health_check_is_problem_details(client: TestClient) -> None:
    refused = [client.get("/health") for _ in range(51)][-1]

    assert refused.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert int(refused.headers["retry-after"]) >= 1
