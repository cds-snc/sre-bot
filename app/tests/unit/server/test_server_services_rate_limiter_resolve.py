"""Unit tests for the host's rate limiter: its selection by store URI, its boot probe, its cancellation at shutdown, and the limiter's close.

The rate-limit store settings provider read by server.services returns settings
built in the test, and the ambient IAM credential provider is replaced with a
recorder, so no AWS call is made. Socket connects raise, so a build that reached
the store fails the test. The probe is run on the in-memory fake and on a stub
whose probe reports failure; the close is observed through the registry's close.
"""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import structlog
import svcs
from structlog.testing import capture_logs

from contracts.security import RateLimiter
from infrastructure.rate_limit.in_memory import InMemoryRateLimiter
from infrastructure.rate_limit.settings import RateLimitStoreSettings
from infrastructure.rate_limit.valkey import ValkeyRateLimiter
from server.services import RateLimitStoreProbe, initialize_core_services, probe_rate_limit_store, register_core_services

pytestmark = pytest.mark.unit

IAM_SETTINGS = {
    "uri": "async+valkey+cluster://cache.example:6379",
    "tls": True,
    "identity": "aws_iam",
    "user_id": "sre-bot-rate-limit",
    "cache_name": "sre-bot-rate-limit",
}


@pytest.fixture(autouse=True)
def _no_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("building the rate limiter must not open a connection")

    monkeypatch.setattr("socket.socket.connect", refuse)
    monkeypatch.setattr("socket.create_connection", refuse)


def _use_settings(monkeypatch: pytest.MonkeyPatch, **values: Any) -> None:
    settings = RateLimitStoreSettings(_env_file=None, **values)
    monkeypatch.setattr("server.services.get_rate_limit_store_settings", lambda: settings)


def _resolve() -> RateLimiter:
    registry = svcs.Registry()
    register_core_services(registry)
    with svcs.Container(registry) as container:
        return container.get(RateLimiter)


def test_the_in_process_uri_resolves_to_the_in_memory_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_settings(monkeypatch)

    assert isinstance(_resolve(), InMemoryRateLimiter)


def test_a_network_uri_resolves_to_the_valkey_limiter_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_settings(monkeypatch, uri="async+valkey://valkey:6379")
    ambient = MagicMock()
    monkeypatch.setattr("server.services.ambient_credential_provider", ambient)

    assert isinstance(_resolve(), ValkeyRateLimiter)
    ambient.assert_not_called()


def test_aws_iam_resolves_to_the_valkey_limiter_with_tokens_for_the_configured_user_and_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_settings(monkeypatch, **IAM_SETTINGS)
    ambient = MagicMock()
    monkeypatch.setattr("server.services.ambient_credential_provider", ambient)

    assert isinstance(_resolve(), ValkeyRateLimiter)
    ambient.assert_called_once_with(user_id="sre-bot-rate-limit", cache_name="sre-bot-rate-limit")


async def test_a_healthy_probe_logs_ready() -> None:
    with capture_logs() as logs:
        await probe_rate_limit_store(InMemoryRateLimiter(), structlog.get_logger())

    assert [entry["event"] for entry in logs] == ["rate_limit_store_ready"]
    assert logs[0]["log_level"] == "info"


async def test_a_failed_probe_logs_no_ready() -> None:
    limiter = AsyncMock(spec=RateLimiter)
    limiter.probe.return_value = False

    with capture_logs() as logs:
        await probe_rate_limit_store(limiter, structlog.get_logger())

    assert "rate_limit_store_ready" not in [entry["event"] for entry in logs]


async def test_startup_probes_the_store_in_the_background_and_the_registry_close_closes_the_limiter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_settings(monkeypatch)
    monkeypatch.setattr("server.services.get_aws_client", MagicMock())
    monkeypatch.setattr("server.configured_systems.get_slack_settings", lambda: MagicMock(tenant=None))
    monkeypatch.setattr("server.configured_systems.get_google_workspace_settings", lambda: MagicMock(tenant=None))
    registry = svcs.Registry()

    with capture_logs() as logs:
        await initialize_core_services(registry, structlog.get_logger())
        await asyncio.sleep(0)
    async with svcs.Container(registry) as container:
        limiter = await container.aget(RateLimiter)
    closed = AsyncMock()
    monkeypatch.setattr(limiter, "aclose", closed)
    await registry.aclose()

    assert "rate_limit_store_ready" in [entry["event"] for entry in logs]
    closed.assert_awaited_once()


async def test_shutdown_cancels_a_pending_probe_before_it_closes_the_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    """A probe still waiting on the store at shutdown is cancelled and awaited, then the limiter is closed."""
    _use_settings(monkeypatch)
    monkeypatch.setattr("server.services.get_aws_client", MagicMock())
    monkeypatch.setattr("server.configured_systems.get_slack_settings", lambda: MagicMock(tenant=None))
    monkeypatch.setattr("server.configured_systems.get_google_workspace_settings", lambda: MagicMock(tenant=None))
    order: list[str] = []
    started = asyncio.Event()

    async def hanging_probe(self: InMemoryRateLimiter) -> bool:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            order.append("probe cancelled")
            raise
        return True

    async def recording_close(self: InMemoryRateLimiter) -> None:
        order.append("limiter closed")

    monkeypatch.setattr(InMemoryRateLimiter, "probe", hanging_probe)
    monkeypatch.setattr(InMemoryRateLimiter, "aclose", recording_close)
    registry = svcs.Registry()

    with capture_logs() as logs:
        await initialize_core_services(registry, structlog.get_logger())
        await started.wait()
        await registry.aclose()

    assert order == ["probe cancelled", "limiter closed"]
    assert "rate_limit_store_ready" not in [entry["event"] for entry in logs]


async def test_cancelling_a_probe_that_already_failed_does_not_raise() -> None:
    """A probe that ended with an error is left to its own report: the registry's close goes on."""

    async def failing() -> None:
        raise RuntimeError("probe crashed")

    probe = RateLimitStoreProbe(asyncio.create_task(failing()))
    await asyncio.sleep(0)

    await probe.cancel()

    assert probe.task.done()
