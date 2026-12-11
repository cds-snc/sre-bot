"""RateLimiter on a Valkey store through the limits library's asyncio moving window.

The storage is built on the first call, so building the limiter does no I/O.
Every store call is bounded by the configured timeout. A store call that raises
anything, or does not answer in time, fails open: the acquisition is allowed and
marked degraded, and one ERROR event rate_limit_store_unavailable per report
interval names the error type and, when the error wraps one, its cause's type;
never the key or the exception text (decisions/security.md).
"""

import asyncio
import math
import time
from collections.abc import Callable
from typing import Any

import structlog
from limits import RateLimitItemPerSecond
from limits.aio.storage import MovingWindowSupport, Storage
from limits.aio.strategies import MovingWindowRateLimiter
from limits.errors import ConfigurationError as LimitsConfigurationError
from limits.storage import storage_from_string
from valkey.credentials import CredentialProvider

from contracts.security import RateDecision, RateLimiter, RatePolicy
from infrastructure.rate_limit.settings import CLUSTER_SCHEME, RateLimitStoreSettings, uri_scheme

logger = structlog.get_logger(__name__)

# The probe counts under this scope and key with an amount no probe reaches.
PROBE_POLICY = RatePolicy(amount=1_000_000, per_seconds=1, scope="probe")
PROBE_KEY = ("probe",)


def _identifier(part: str) -> str:
    # limits joins identifiers with "/": escaping it (and the escape character) keeps two keys apart.
    return part.replace("%", "%25").replace("/", "%2F")


class ValkeyRateLimiter(RateLimiter):
    """Moving-window limits on the store the settings name, shared by every instance on it."""

    def __init__(
        self,
        settings: RateLimitStoreSettings,
        *,
        credential_provider: CredentialProvider | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._credential_provider = credential_provider
        self._clock = clock
        self._storage: Storage | None = None
        self._strategy: MovingWindowRateLimiter | None = None
        self._last_report: float | None = None

    def _build(self) -> MovingWindowRateLimiter:
        if self._strategy is None:
            # limits types its options as scalars; the client also takes the credential provider object.
            options: dict[str, Any] = {}
            if uri_scheme(self._settings.uri) != "async+memory":
                options = {
                    "key_prefix": self._settings.key_prefix,
                    "implementation": "valkey",
                    "socket_connect_timeout": self._settings.probe_timeout_seconds,
                }
                if self._credential_provider is not None:
                    options["credential_provider"] = self._credential_provider
                if uri_scheme(self._settings.uri) == CLUSTER_SCHEME and self._settings.tls:
                    options["ssl"] = True
            storage = storage_from_string(self._settings.uri, wrap_exceptions=True, **options)
            if not isinstance(storage, Storage) or not isinstance(storage, MovingWindowSupport):
                raise LimitsConfigurationError(f"storage {type(storage).__name__} has no moving window")
            self._storage = storage
            self._strategy = MovingWindowRateLimiter(storage)
        return self._strategy

    async def acquire(self, policy: RatePolicy, key: tuple[str, ...]) -> RateDecision:
        """Count key under policy; a store failure is allowed and marked degraded."""
        item = RateLimitItemPerSecond(policy.amount, policy.per_seconds)
        identifiers = [_identifier(part) for part in (policy.scope, *key)]
        try:
            async with asyncio.timeout(self._settings.timeout_seconds):
                strategy = self._build()
                if await strategy.hit(item, *identifiers):
                    return RateDecision(allowed=True)
                stats = await strategy.get_window_stats(item, *identifiers)
        except Exception as error:  # noqa: BLE001 - every store failure fails open
            self._report_unavailable(error)
            return RateDecision(allowed=True, degraded=True)
        return RateDecision(allowed=False, retry_after_seconds=max(1, math.ceil(stats.reset_time - time.time())))

    async def probe(self) -> bool:
        """Count once under the probe policy, through the same scripts an acquisition runs."""
        item = RateLimitItemPerSecond(PROBE_POLICY.amount, PROBE_POLICY.per_seconds)
        try:
            async with asyncio.timeout(self._settings.probe_timeout_seconds):
                await self._build().hit(item, PROBE_POLICY.scope, *PROBE_KEY)
        except Exception as error:  # noqa: BLE001 - every store failure fails open
            self._report_unavailable(error)
            return False
        return True

    async def aclose(self) -> None:
        """Close the store client's connections, if one was built."""
        storage, self._storage, self._strategy = self._storage, None, None
        client = getattr(getattr(storage, "bridge", None), "storage", None)
        if client is not None:
            await client.aclose()

    def _report_unavailable(self, error: BaseException) -> None:
        now = self._clock()
        if self._last_report is not None and now - self._last_report < self._settings.unavailable_report_interval_seconds:
            return
        self._last_report = now
        cause = error.__cause__ or error.__context__
        if cause is None:
            logger.error("rate_limit_store_unavailable", error_type=type(error).__name__)
        else:
            logger.error("rate_limit_store_unavailable", error_type=type(error).__name__, cause_type=type(cause).__name__)
