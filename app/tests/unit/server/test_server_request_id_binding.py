"""Unit tests for the request_id middleware: which id a request gets, its echo, and its binding.

A minimal Starlette app is wrapped in the middleware, so each case exercises only the
id rules; the real application's wiring is covered in test_server.py. Routes report
the structlog context they see, which is what every log line inside them merges.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
import structlog
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient
from structlog.testing import LogCapture

from server.request_id import RequestIdMiddleware

pytestmark = pytest.mark.unit

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = f"00-{TRACE_ID}-00f067aa0ba902b7-01"


def _context(_request: Request) -> JSONResponse:
    return JSONResponse({"request_id": structlog.contextvars.get_contextvars().get("request_id")})


def _client(max_chars: int = 128) -> TestClient:
    app = Starlette(
        routes=[Route("/context", _context)],
        middleware=[Middleware(RequestIdMiddleware, max_chars=max_chars)],
    )
    return TestClient(app)


def _is_uuid4(value: str) -> bool:
    try:
        return uuid.UUID(value).version == 4
    except ValueError:
        return False


def test_a_request_without_an_id_gets_a_generated_uuid4_bound_and_echoed():
    """No inbound id: a UUIDv4 is generated, bound for the route and echoed in X-Request-ID."""
    response = _client().get("/context")

    assert _is_uuid4(response.headers["x-request-id"])
    assert response.json()["request_id"] == response.headers["x-request-id"]


@pytest.mark.parametrize("inbound", ["req-123", "a" * 128, "Ab9._:@-", "1234abcd@host"])
def test_a_valid_inbound_x_request_id_is_kept(inbound):
    """An X-Request-ID of allowed characters within the cap is bound and echoed unchanged."""
    response = _client().get("/context", headers={"X-Request-ID": inbound})

    assert response.headers["x-request-id"] == inbound
    assert response.json()["request_id"] == inbound


@pytest.mark.parametrize(
    "inbound",
    ["", "a" * 129, "has space", "tab\tinside", "semi;colon", "<script>", "é-accent", "slash/es"],
)
def test_a_malformed_inbound_x_request_id_is_silently_replaced(inbound):
    """An empty, over-long or disallowed X-Request-ID is replaced by a generated UUIDv4, never cleaned up."""
    response = _client().get("/context", headers={"X-Request-ID": inbound.encode()})

    assert _is_uuid4(response.headers["x-request-id"])
    assert response.json()["request_id"] == response.headers["x-request-id"]


def test_the_length_cap_comes_from_the_middleware_setting():
    """The cap is the configured maximum: a 20-character id passes at 20 and is replaced at 19."""
    inbound = "b" * 20

    assert _client(max_chars=20).get("/context", headers={"X-Request-ID": inbound}).headers["x-request-id"] == inbound
    assert _client(max_chars=19).get("/context", headers={"X-Request-ID": inbound}).headers["x-request-id"] != inbound


def test_a_valid_traceparent_forwards_its_trace_id():
    """Without X-Request-ID, a valid W3C traceparent's trace-id becomes the request id."""
    response = _client().get("/context", headers={"traceparent": TRACEPARENT})

    assert response.headers["x-request-id"] == TRACE_ID
    assert response.json()["request_id"] == TRACE_ID


@pytest.mark.parametrize(
    "traceparent",
    [
        f"01-{TRACE_ID}-00f067aa0ba902b7-01",
        f"cc-{TRACE_ID}-00f067aa0ba902b7-09-future-field",
    ],
)
def test_a_future_traceparent_version_forwards_its_trace_id(traceparent):
    """A version above 00 other than ff is parsed by its first 55 characters, as W3C Trace Context requires."""
    response = _client().get("/context", headers={"traceparent": traceparent})

    assert response.headers["x-request-id"] == TRACE_ID


@pytest.mark.parametrize(
    "traceparent",
    [
        f"ff-{TRACE_ID}-00f067aa0ba902b7-01",  # version ff is invalid
        f"00-{'0' * 32}-00f067aa0ba902b7-01",  # all-zero trace-id
        f"00-{TRACE_ID}-{'0' * 16}-01",  # all-zero parent-id
        f"00-{TRACE_ID.upper()}-00f067aa0ba902b7-01",  # upper-case hex
        f"00-{TRACE_ID[:-1]}-00f067aa0ba902b7-01",  # short trace-id
        f"00-{TRACE_ID}-00f067aa0ba902b7",  # no flags
        f"00-{TRACE_ID}-00f067aa0ba902b7-01-extra",  # trailing field on version 00
        f"0g-{TRACE_ID}-00f067aa0ba902b7-01",  # version not hex
        f"01-{TRACE_ID}-00f067aa0ba902b7-01extra",  # future version: flags not followed by a dash
        f"01-{TRACE_ID}-00f067aa0ba902b7",  # future version shorter than 55 characters
        f"01-{'0' * 32}-00f067aa0ba902b7-01",  # future version: all-zero trace-id
        "garbage",
    ],
)
def test_a_malformed_traceparent_is_ignored(traceparent):
    """An invalid traceparent is ignored, as W3C Trace Context requires, and a UUIDv4 is generated."""
    response = _client().get("/context", headers={"traceparent": traceparent})

    assert _is_uuid4(response.headers["x-request-id"])


def test_x_request_id_wins_over_traceparent():
    """When both are valid, the explicit X-Request-ID is the request id."""
    response = _client().get("/context", headers={"X-Request-ID": "explicit-1", "traceparent": TRACEPARENT})

    assert response.headers["x-request-id"] == "explicit-1"


def test_a_malformed_x_request_id_falls_back_to_a_valid_traceparent():
    """A malformed X-Request-ID is discarded before the traceparent is considered."""
    response = _client().get("/context", headers={"X-Request-ID": "bad id", "traceparent": TRACEPARENT})

    assert response.headers["x-request-id"] == TRACE_ID


def test_an_inbound_x_request_id_response_header_is_not_duplicated():
    """A route that already set X-Request-ID still answers with exactly one, the bound id."""

    def _sets_header(_request: Request) -> JSONResponse:
        return JSONResponse({}, headers={"X-Request-ID": "from-route"})

    app = Starlette(
        routes=[Route("/sets", _sets_header)],
        middleware=[Middleware(RequestIdMiddleware, max_chars=128)],
    )
    response = TestClient(app).get("/sets", headers={"X-Request-ID": "inbound-1"})

    assert response.headers.get_list("x-request-id") == ["inbound-1"]


def test_request_id_does_not_leak_between_sequential_requests():
    """Two requests in a row each see their own id, and none remains bound after a request."""
    client = _client()

    first = client.get("/context", headers={"X-Request-ID": "first-1"})
    second = client.get("/context")

    assert first.json()["request_id"] == "first-1"
    assert second.json()["request_id"] == second.headers["x-request-id"] != "first-1"
    assert "request_id" not in structlog.contextvars.get_contextvars()


def test_a_log_line_inside_a_route_carries_request_id():
    """A structlog event emitted in a route, rendered through merge_contextvars, carries the request id."""
    captured = LogCapture()
    saved = structlog.get_config()
    structlog.configure(processors=[structlog.contextvars.merge_contextvars, captured])

    def _logs(_request: Request) -> JSONResponse:
        structlog.get_logger().info("inside_route")
        return JSONResponse({})

    app = Starlette(routes=[Route("/logs", _logs)], middleware=[Middleware(RequestIdMiddleware, max_chars=128)])
    try:
        TestClient(app).get("/logs", headers={"X-Request-ID": "logged-1"})
    finally:
        structlog.configure(**saved)

    assert [entry["request_id"] for entry in captured.entries if entry["event"] == "inside_route"] == ["logged-1"]


def test_lifespan_and_non_http_scopes_pass_through():
    """The lifespan scope reaches the app unchanged, so startup and shutdown still run."""
    started: list[bool] = []

    @asynccontextmanager
    async def _lifespan(_app: Starlette) -> AsyncIterator[None]:
        started.append(True)
        yield

    app = Starlette(
        routes=[Route("/context", _context)],
        middleware=[Middleware(RequestIdMiddleware, max_chars=128)],
        lifespan=_lifespan,
    )
    with TestClient(app) as client:
        assert client.get("/context").status_code == 200

    assert started == [True]
