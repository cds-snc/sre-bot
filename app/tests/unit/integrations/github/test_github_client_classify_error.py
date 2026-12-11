"""Tests for ``classify_github_error``: each expected httpx and body-parse failure family maps onto
the closed status set, GitHub's rate-limit signals are told apart from a refused permission, and
anything else propagates.

httpx error objects and a ``json.JSONDecodeError`` are constructed directly; the clock the reset
delay is measured against is pinned. Nothing reaches the network.
"""

import json
import time

import httpx
import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from integrations.github.client import classify_github_error

pytestmark = pytest.mark.unit

_REQUEST = httpx.Request("PUT", "https://api.github.com/orgs/cds-snc/blocks/someone")
_NOW = 1_800_000_000


def _status_error(status_code: int, headers: dict[str, str] | None = None) -> httpx.HTTPStatusError:
    response = httpx.Response(status_code=status_code, headers=headers or {}, request=_REQUEST)
    return httpx.HTTPStatusError(f"HTTP {status_code}", request=_REQUEST, response=response)


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (401, (OperationStatus.UNAUTHORIZED, ErrorCode.UNAUTHENTICATED, None)),
        (403, (OperationStatus.UNAUTHORIZED, ErrorCode.FORBIDDEN, None)),
        (404, (OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND, None)),
        (500, (OperationStatus.TRANSIENT_ERROR, ErrorCode.SERVER_ERROR, None)),
        (503, (OperationStatus.TRANSIENT_ERROR, ErrorCode.SERVER_ERROR, None)),
        (422, (OperationStatus.PERMANENT_ERROR, ErrorCode.HTTP_ERROR, None)),
        (400, (OperationStatus.PERMANENT_ERROR, ErrorCode.HTTP_ERROR, None)),
    ],
)
def test_http_status_families(status_code: int, expected: tuple[OperationStatus, str, None]) -> None:
    assert classify_github_error(_status_error(status_code)) == expected


@pytest.mark.parametrize(
    ("status_code", "headers", "retry_after"),
    [
        (429, {}, None),
        (429, {"Retry-After": "42"}, 42),
        (403, {"Retry-After": "60"}, 60),
        (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(_NOW + 90)}, 90),
        (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(_NOW - 5)}, 0),
        (403, {"X-RateLimit-Remaining": "0"}, None),
        (429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, None),
    ],
)
def test_a_rate_limit_is_transient_with_the_delay_github_gives(
    monkeypatch: pytest.MonkeyPatch, status_code: int, headers: dict[str, str], retry_after: int | None
) -> None:
    """GitHub signals primary and secondary limits with 403 or 429 and Retry-After or an exhausted
    X-RateLimit-Remaining; the delay is Retry-After's seconds, else the time to X-RateLimit-Reset."""
    monkeypatch.setattr(time, "time", lambda: float(_NOW))

    assert classify_github_error(_status_error(status_code, headers)) == (
        OperationStatus.TRANSIENT_ERROR,
        ErrorCode.RATE_LIMITED,
        retry_after,
    )


def test_a_403_with_quota_left_is_a_refused_permission() -> None:
    """A remaining quota means the 403 is the app lacking a permission, which a retry never fixes."""
    error = _status_error(403, {"X-RateLimit-Remaining": "4999"})

    assert classify_github_error(error) == (OperationStatus.UNAUTHORIZED, ErrorCode.FORBIDDEN, None)


def test_a_timeout_is_transient() -> None:
    assert classify_github_error(httpx.ReadTimeout("slow", request=_REQUEST)) == (
        OperationStatus.TRANSIENT_ERROR,
        ErrorCode.TIMEOUT,
        None,
    )


def test_a_connection_failure_is_transient() -> None:
    assert classify_github_error(httpx.ConnectError("refused", request=_REQUEST)) == (
        OperationStatus.TRANSIENT_ERROR,
        ErrorCode.CONNECTION_ERROR,
        None,
    )


def test_an_unparseable_body_is_a_permanent_invalid_response() -> None:
    exc = json.JSONDecodeError("Expecting value", "<html>", 0)

    assert classify_github_error(exc) == (OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_RESPONSE, None)


def test_an_unexpected_exception_propagates() -> None:
    with pytest.raises(KeyError):
        classify_github_error(KeyError("token"))
