"""Unit tests for the Notify adapter: one bounded call, classified, the key in the body only.

The adapter gets its client from a factory, as in production; here the factory builds a real
httpx client over ``httpx.MockTransport``, so nothing reaches the network.
"""

import asyncio
import json
import traceback
from collections.abc import Callable

import httpx
import pytest
from structlog.testing import capture_logs

from contracts.operations import ErrorCode, OperationStatus
from features.notify_key_leak.adapters.notify import NotifyKeyRevoker
from features.notify_key_leak.domain import Revocation, parse_report
from tests.unit.features.notify_key_leak.conftest import KEY, LOCATION, SECRET, message

pytestmark = pytest.mark.unit

type Answer = Callable[[httpx.Request], httpx.Response]


def _revoker(answer: Answer, requests: list[httpx.Request] | None = None, timeout: float = 2.0) -> NotifyKeyRevoker:
    def handle(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        return answer(request)

    def build() -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url="https://notify.example.test", transport=httpx.MockTransport(handle))

    return NotifyKeyRevoker(build, timeout_seconds=timeout)


def _report():
    report = parse_report(message())
    assert report is not None
    return report


@pytest.mark.parametrize(
    ("status", "body", "outcome"),
    [
        (201, {"result": "ok"}, Revocation.REVOKED),
        (200, {"result": "ok"}, Revocation.NOT_FOUND),
        (200, {"result": "already_revoked"}, Revocation.ALREADY_REVOKED),
        (200, {"result": "other"}, Revocation.NOT_FOUND),
        (200, ["already_revoked"], Revocation.NOT_FOUND),
        (200, None, Revocation.NOT_FOUND),
        (201, {"result": "already_revoked"}, Revocation.REVOKED),
    ],
    ids=["revoked", "not-found", "already-revoked", "unknown-word", "not-an-object", "no-body", "word-only-read-on-200"],
)
async def test_the_confirmed_outcomes(status: int, body: object, outcome: Revocation) -> None:
    requests: list[httpx.Request] = []
    answer = httpx.Response(status) if body is None else httpx.Response(status, json=body)

    result = await _revoker(lambda _: answer, requests).revoke(_report())

    assert result.data is outcome
    (request,) = requests
    assert (request.method, request.url.path) == ("POST", "/sre-tools/api-key-revoke")
    assert KEY not in str(request.url) and KEY not in str(request.headers)
    assert json.loads(request.content) == {
        "token": KEY,
        "type": "cds_canada_notify_api_key",
        "url": LOCATION,
        "source": "commit",
    }


@pytest.mark.parametrize(
    ("status", "expected", "code"),
    [
        (400, OperationStatus.PERMANENT_ERROR, ErrorCode.HTTP_ERROR),
        (401, OperationStatus.UNAUTHORIZED, ErrorCode.UNAUTHENTICATED),
        (403, OperationStatus.UNAUTHORIZED, ErrorCode.FORBIDDEN),
        (404, OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND),
        (429, OperationStatus.TRANSIENT_ERROR, ErrorCode.RATE_LIMITED),
        (503, OperationStatus.TRANSIENT_ERROR, ErrorCode.SERVER_ERROR),
        (204, OperationStatus.PERMANENT_ERROR, ErrorCode.HTTP_ERROR),
        (302, OperationStatus.PERMANENT_ERROR, ErrorCode.HTTP_ERROR),
    ],
)
async def test_every_other_answer_is_classified(status: int, expected: OperationStatus, code: str) -> None:
    headers = {"Retry-After": "17"} if status == 429 else {}

    result = await _revoker(lambda _: httpx.Response(status, headers=headers)).revoke(_report())

    assert (result.status, result.error_code, result.retry_after) == (expected, code, 17 if status == 429 else None)


@pytest.mark.parametrize(
    ("error", "code"),
    [(httpx.ReadTimeout("slow"), ErrorCode.TIMEOUT), (httpx.ConnectError("down"), ErrorCode.CONNECTION_ERROR)],
)
async def test_a_call_that_did_not_complete_is_transient(error: httpx.HTTPError, code: str) -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise error

    result = await _revoker(fail).revoke(_report())

    assert (result.status, result.error_code) == (OperationStatus.TRANSIENT_ERROR, code)


async def test_a_stalled_call_is_cut_at_the_total_bound() -> None:
    """httpx bounds each phase of a call; the adapter bounds the whole of it."""

    async def stall(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(201)

    def build() -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url="https://notify.example.test", transport=httpx.MockTransport(stall))

    async with asyncio.timeout(1):
        result = await NotifyKeyRevoker(build, timeout_seconds=0.02).revoke(_report())

    assert (result.status, result.error_code) == (OperationStatus.TRANSIENT_ERROR, ErrorCode.TIMEOUT)


async def test_with_no_notify_tenant_the_call_is_refused() -> None:
    result = await NotifyKeyRevoker(None, timeout_seconds=2.0).revoke(_report())

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.CONFIG_NOT_CONFIGURED)


async def test_an_unexpected_error_propagates_without_the_key() -> None:
    def bug(_: httpx.Request) -> httpx.Response:
        raise RuntimeError("bug")

    with pytest.raises(RuntimeError) as raised:
        await _revoker(bug).revoke(_report())

    assert SECRET not in "".join(traceback.format_exception(raised.value))


@pytest.mark.parametrize("status", [200, 201, 400, 401, 429, 503])
async def test_no_log_or_result_carries_the_key(status: int, caplog: pytest.LogCaptureFixture) -> None:
    """A vendor that echoes the body back leaks nothing either."""
    caplog.set_level("DEBUG")

    with capture_logs() as logs:
        result = await _revoker(lambda request: httpx.Response(status, content=request.content)).revoke(_report())

    assert SECRET not in f"{logs}{caplog.text}{result}{result.cause!r}"
