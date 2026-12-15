"""``KeyRevoker`` over the GC Notify API.

The inbox is the one retry point (decisions/outbound-clients.md): one call per attempt, its whole
length bounded, its failures classified. Errors are re-worded rather than chained: the request
body holds the key.
"""

import asyncio
from collections.abc import Callable

import httpx

from contracts.operations import ErrorCode, OperationResult
from features.notify_key_leak.domain import LeakReport, Revocation
from features.notify_key_leak.interfaces import KeyRevoker
from features.notify_key_leak.settings import NotifyApiKeyLeakSettings
from integrations.notify import build_notify_client, classify_notify_error, get_notify_settings

_REVOKE_PATH = "/sre-tools/api-key-revoke"
_CONFIRMED = {201: Revocation.REVOKED, 200: Revocation.NOT_FOUND}
_ALREADY_REVOKED = "already_revoked"


class NotifyKeyRevoker(KeyRevoker):
    """Revokes keys through clients ``build_client`` makes; None means GC Notify is not configured."""

    def __init__(self, build_client: Callable[[], httpx.AsyncClient] | None, *, timeout_seconds: float) -> None:
        self._build_client = build_client
        self._timeout_seconds = timeout_seconds

    async def revoke(self, report: LeakReport) -> OperationResult[Revocation]:
        """Post the report once; httpx bounds each phase of the call and this bounds the whole."""
        if self._build_client is None:
            return OperationResult.permanent_error("GC Notify is not configured", ErrorCode.CONFIG_NOT_CONFIGURED)
        body = {"token": report.token, "type": report.type, "url": report.url, "source": report.source}
        try:
            async with asyncio.timeout(self._timeout_seconds), self._build_client() as client:
                response = await client.post(_REVOKE_PATH, json=body)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            status, code, retry_after = classify_notify_error(exc)
            return OperationResult.error(
                status=status, message="GC Notify did not confirm the revocation", error_code=code, retry_after=retry_after
            )
        except TimeoutError:
            return OperationResult.transient_error("GC Notify did not answer in time", ErrorCode.TIMEOUT)
        outcome = _CONFIRMED.get(response.status_code)
        if outcome is None:
            return OperationResult.permanent_error("GC Notify gave an unexpected answer", ErrorCode.HTTP_ERROR)
        if response.status_code == 200 and _result_of(response) == _ALREADY_REVOKED:
            outcome = Revocation.ALREADY_REVOKED
        return OperationResult.success(data=outcome)


def _result_of(response: httpx.Response) -> object:
    """The ``result`` member of a JSON object body; None for any other body."""
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("result") if isinstance(body, dict) else None


def build_key_revoker(settings: NotifyApiKeyLeakSettings) -> NotifyKeyRevoker:
    """The revoker for the configured tenant, under this feature's own bounds."""
    notify = get_notify_settings()

    def build() -> httpx.AsyncClient:
        return build_notify_client(
            notify, timeout_seconds=settings.revoke_timeout_seconds, connect_retries=settings.connect_retries
        )

    return NotifyKeyRevoker(build if notify.tenant is not None else None, timeout_seconds=settings.revoke_timeout_seconds)
