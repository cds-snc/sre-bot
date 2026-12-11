"""The Valkey adapter fails open when its store cannot be reached, and says so once per interval.

The adapter points at a port nothing listens on, so every call fails with a
refused connection, or is held past its timeout by a store that never answers.
Time is an injected clock the test moves. Each failed acquisition is allowed and
marked degraded; the ERROR event rate_limit_store_unavailable is logged once per
report interval per instance, naming the error type and never the key or the
exception text. The same holds for failures the client raises outside its own
error family: a cluster that cannot be discovered, and a credential provider that
raises; the line then also names the cause's type. Each line carries exactly the
event, its level, the error type and, when present, the cause type, so any added
field fails the test. The probe of an unreachable store reports False.
"""

import asyncio
from collections.abc import MutableMapping
from typing import Any

import pytest
from structlog.testing import capture_logs
from valkey.credentials import CredentialProvider

from contracts.security import RatePolicy
from infrastructure.rate_limit.settings import RateLimitStoreSettings
from infrastructure.rate_limit.valkey import ValkeyRateLimiter

pytestmark = pytest.mark.unit

POLICY = RatePolicy(amount=1, per_seconds=60, scope="fail-open")
KEY = ("address", "203.0.113.77")
UNREACHABLE_URI = "async+valkey://127.0.0.1:1"


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _limiter(
    clock: _Clock,
    uri: str = UNREACHABLE_URI,
    timeout_seconds: float = 0.5,
    credential_provider: CredentialProvider | None = None,
) -> ValkeyRateLimiter:
    settings = RateLimitStoreSettings(
        _env_file=None, uri=uri, timeout_seconds=timeout_seconds, unavailable_report_interval_seconds=60
    )
    return ValkeyRateLimiter(settings, credential_provider=credential_provider, clock=clock)


class _BrokenCredentials(CredentialProvider):
    def get_credentials(self) -> tuple[str, str]:
        raise RuntimeError("no credentials")


REPORT_FIELD_SETS = (
    {"event", "log_level", "error_type"},
    {"event", "log_level", "error_type", "cause_type"},
)


def _unavailable(logs: list[MutableMapping[str, Any]]) -> list[MutableMapping[str, Any]]:
    return [entry for entry in logs if entry["event"] == "rate_limit_store_unavailable"]


async def test_unreachable_store_allows_and_marks_degraded():
    limiter = _limiter(_Clock())
    try:
        decisions = [await limiter.acquire(POLICY, KEY) for _ in range(3)]
    finally:
        await limiter.aclose()

    assert all(decision.allowed and decision.degraded for decision in decisions)
    assert all(decision.retry_after_seconds == 0 for decision in decisions)


async def test_unavailable_is_reported_once_per_interval_without_the_key():
    clock = _Clock()
    limiter = _limiter(clock)
    try:
        with capture_logs() as logs:
            await limiter.acquire(POLICY, KEY)
            clock.now += 59
            await limiter.acquire(POLICY, KEY)
            clock.now += 1
            await limiter.acquire(POLICY, KEY)
    finally:
        await limiter.aclose()

    reports = _unavailable(logs)
    assert len(reports) == 2
    for report in reports:
        assert report["log_level"] == "error"
        assert set(report) in REPORT_FIELD_SETS
        assert KEY[1] not in repr(report)


async def test_a_store_that_never_answers_times_out_and_fails_open():
    release = asyncio.Event()

    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await release.wait()
        writer.close()

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    limiter = _limiter(_Clock(), uri=f"async+valkey://127.0.0.1:{port}", timeout_seconds=0.1)
    try:
        with capture_logs() as logs:
            decision = await limiter.acquire(POLICY, KEY)
    finally:
        await limiter.aclose()
        release.set()
        server.close()
        await server.wait_closed()

    assert decision.allowed and decision.degraded
    assert [report["error_type"] for report in _unavailable(logs)] == ["TimeoutError"]


async def test_probe_of_an_unreachable_store_reports_false():
    limiter = _limiter(_Clock())
    try:
        with capture_logs() as logs:
            healthy = await limiter.probe()
    finally:
        await limiter.aclose()

    assert healthy is False
    assert len(_unavailable(logs)) == 1


async def test_an_undiscoverable_cluster_fails_open_and_names_the_cause_type():
    limiter = _limiter(_Clock(), uri="async+valkey+cluster://127.0.0.1:1")
    try:
        with capture_logs() as logs:
            decision = await limiter.acquire(POLICY, KEY)
    finally:
        await limiter.aclose()

    assert decision.allowed and decision.degraded
    reports = _unavailable(logs)
    assert [(report["error_type"], report["cause_type"]) for report in reports] == [("ValkeyClusterException", "ConnectionError")]
    assert [set(report) for report in reports] == [REPORT_FIELD_SETS[1]]


async def test_a_credential_provider_that_raises_fails_open_on_acquire_and_probe():
    async def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.close()

    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    limiter = _limiter(_Clock(), uri=f"async+valkey+cluster://127.0.0.1:{port}", credential_provider=_BrokenCredentials())
    try:
        with capture_logs() as logs:
            decision = await limiter.acquire(POLICY, KEY)
            healthy = await limiter.probe()
    finally:
        await limiter.aclose()
        server.close()
        await server.wait_closed()

    assert decision.allowed and decision.degraded
    assert healthy is False
    reports = _unavailable(logs)
    assert [report["cause_type"] for report in reports] == ["RuntimeError"]
    assert [set(report) for report in reports] == [REPORT_FIELD_SETS[1]]
