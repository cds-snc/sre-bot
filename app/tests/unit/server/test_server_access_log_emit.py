"""Unit tests: the access log middleware logs one http_request_completed event per HTTP request.

A small FastAPI app sits behind the middleware and is driven with TestClient, so routing,
streaming and the server error middleware behave as in production. structlog's
capture_logs records each event with its fields; assertions read the OpenTelemetry field
names, the level and the redacted values. A cancelled request is driven at the ASGI level
with a stub app, because no HTTP client can leave before the response starts in-process.
"""

import asyncio
from collections.abc import Iterator, MutableMapping, Sequence
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send
from structlog.testing import capture_logs

from server.access_log import ACCESS_EVENT, AccessLogMiddleware
from server.request_source import current_source_address

pytestmark = pytest.mark.unit

TEMPLATES = ("/hook/{webhook_id}",)
STREAM_PAUSE_SECONDS = 0.05


def _app(*, user_agent_max_chars: int = 256) -> FastAPI:
    app = FastAPI()

    @app.get("/version")
    def version() -> dict[str, str]:
        return {"version": "test"}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/items/{item_id}")
    def item(item_id: str) -> dict[str, str]:
        return {"id": item_id}

    @app.post("/hook/{webhook_id}")
    def hook(webhook_id: str) -> dict[str, str]:
        return {}

    @app.get("/source")
    async def source() -> dict[str, str | None]:
        return {"address": current_source_address()}

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("route exploded")

    @app.get("/stream")
    def stream() -> StreamingResponse:
        async def chunks() -> Any:
            yield b"a"
            await asyncio.sleep(STREAM_PAUSE_SECONDS)
            yield b"b"

        return StreamingResponse(chunks())

    app.add_middleware(AccessLogMiddleware, redacted_route_templates=TEMPLATES, user_agent_max_chars=user_agent_max_chars)
    return app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(_app(), raise_server_exceptions=False) as test_client:
        yield test_client


def _scope(*, path: str = "/items/1", query: bytes = b"") -> Scope:
    return {
        "type": "http",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "query_string": query,
        "headers": [],
        "http_version": "1.1",
        "client": ("203.0.113.9", 0),
    }


async def _receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


async def _discard(message: Message) -> None:
    return None


async def _answer_200(scope: Scope, receive: Receive, send: Send) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"", "more_body": False})


def _access_events(logs: Sequence[MutableMapping[str, Any]]) -> list[MutableMapping[str, Any]]:
    return [entry for entry in logs if entry["event"] == ACCESS_EVENT]


def test_a_request_logs_one_event_with_the_opentelemetry_fields(client: TestClient) -> None:
    """A routed GET logs once at INFO with method, scheme, path, query, route, status, client, protocol and agent."""
    with capture_logs() as logs:
        client.get("/items/42?view=full", headers={"User-Agent": "probe/1.0"})

    (event,) = _access_events(logs)
    assert event["log_level"] == "info"
    assert event["http.request.method"] == "GET"
    assert event["url.scheme"] == "http"
    assert event["url.path"] == "/items/42"
    assert event["url.query"] == "view=full"
    assert event["http.route"] == "/items/{item_id}"
    assert event["http.response.status_code"] == 200
    assert event["client.address"] == "testclient"
    assert event["network.protocol.version"] == "1.1"
    assert event["user_agent.original"] == "probe/1.0"
    assert isinstance(event["http_request_duration_s"], float)
    assert "error.type" not in event


def test_an_unrouted_request_has_no_route_and_no_query(client: TestClient) -> None:
    """A 404 names no route, and a request without a query string carries no url.query."""
    with capture_logs() as logs:
        client.get("/missing")

    (event,) = _access_events(logs)
    assert event["http.response.status_code"] == 404
    assert "http.route" not in event
    assert "url.query" not in event


def test_an_unhandled_exception_logs_500_with_its_type_and_no_traceback(client: TestClient) -> None:
    """The server's error middleware answers 500; the event records that status and the exception type at INFO."""
    with capture_logs() as logs:
        response = client.get("/boom")

    assert response.status_code == 500
    (event,) = _access_events(logs)
    assert event["log_level"] == "info"
    assert event["http.response.status_code"] == 500
    assert event["error.type"] == "RuntimeError"
    assert "exc_info" not in event
    assert "exception" not in event


def test_a_streamed_body_is_timed_until_its_last_chunk(client: TestClient) -> None:
    """The duration covers the whole body, not only the time to the response start."""
    with capture_logs() as logs:
        client.get("/stream")

    (event,) = _access_events(logs)
    assert event["http_request_duration_s"] >= STREAM_PAUSE_SECONDS


@pytest.mark.parametrize("path", ["/version", "/health"])
def test_an_exact_liveness_hit_logs_at_debug(client: TestClient, path: str) -> None:
    """GET on a liveness path answered 200 with no query string is classified DEBUG."""
    with capture_logs() as logs:
        client.get(path)

    (event,) = _access_events(logs)
    assert event["log_level"] == "debug"


@pytest.mark.parametrize(
    ("method", "target"),
    [("GET", "/version?x=1"), ("POST", "/version"), ("GET", "/version/")],
)
def test_any_other_request_on_a_liveness_path_logs_at_info(client: TestClient, method: str, target: str) -> None:
    """A query string, another method or another status keeps the INFO level, so probing stays visible."""
    with capture_logs() as logs:
        client.request(method, target, follow_redirects=False)

    (event,) = _access_events(logs)
    assert event["log_level"] == "info"


def test_a_credential_path_logs_its_template_and_query_keys_only(client: TestClient) -> None:
    """A path under a redacted template logs the template, and its query keeps keys with empty values."""
    with capture_logs() as logs:
        client.post("/hook/tok-123?source=x&mode=y")

    (event,) = _access_events(logs)
    assert event["url.path"] == "/hook/{webhook_id}"
    assert event["url.query"] == "source=&mode="
    assert event["http.route"] == "/hook/{webhook_id}"
    assert event["client.address"] == "testclient"
    assert event["http.response.status_code"] == 200
    assert "tok-123" not in repr(event)


async def test_a_credential_path_with_repeated_slashes_is_still_redacted() -> None:
    """Runs of slashes are collapsed before the template match, so ``//hook/<token>`` logs as the template.

    Driven at the ASGI level: an HTTP client reads a leading ``//`` as a host name.
    """
    with capture_logs() as logs:
        await AccessLogMiddleware(_answer_200, redacted_route_templates=TEMPLATES, user_agent_max_chars=256)(
            _scope(path="//hook/tok-789"), _receive, _discard
        )

    (event,) = _access_events(logs)
    assert event["url.path"] == "/hook/{webhook_id}"
    assert "tok-789" not in repr(event)


def test_signature_query_values_are_redacted_on_any_path(client: TestClient) -> None:
    """OpenTelemetry's signature keys keep their key and log REDACTED as the value; other values stay."""
    with capture_logs() as logs:
        client.get("/items/1?X-Amz-Signature=abc&sig=def&page=2")

    (event,) = _access_events(logs)
    assert event["url.query"] == "X-Amz-Signature=REDACTED&sig=REDACTED&page=2"


def test_an_unknown_method_logs_as_other_with_the_original() -> None:
    """A method outside OpenTelemetry's known set logs as _OTHER, keeping the method sent in its own field."""
    with TestClient(_app(), raise_server_exceptions=False) as test_client, capture_logs() as logs:
        test_client.request("PROPFIND", "/items/1")

    (event,) = _access_events(logs)
    assert event["http.request.method"] == "_OTHER"
    assert event["http.request.method_original"] == "PROPFIND"


def test_the_user_agent_is_capped() -> None:
    """A user agent longer than the cap is cut to the cap."""
    with TestClient(_app(user_agent_max_chars=32), raise_server_exceptions=False) as test_client, capture_logs() as logs:
        test_client.get("/version?x=1", headers={"User-Agent": "a" * 100})

    (event,) = _access_events(logs)
    assert event["user_agent.original"] == "a" * 32


async def test_a_request_cancelled_before_the_response_starts_logs_without_a_status() -> None:
    """When the server cancels the request before any response starts, the event has no status and the cancel propagates."""

    async def cancelled(scope: Scope, receive: Receive, send: Send) -> None:
        raise asyncio.CancelledError

    middleware = AccessLogMiddleware(cancelled, redacted_route_templates=TEMPLATES, user_agent_max_chars=256)
    with capture_logs() as logs, pytest.raises(asyncio.CancelledError):
        await middleware(_scope(), _receive, _discard)

    (event,) = _access_events(logs)
    assert "http.response.status_code" not in event
    assert "error.type" not in event
    assert event["client.address"] == "203.0.113.9"


async def test_non_http_scopes_pass_through_without_an_event() -> None:
    """Lifespan and websocket scopes reach the app unchanged and log nothing."""
    seen: list[str] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    middleware = AccessLogMiddleware(app, redacted_route_templates=TEMPLATES, user_agent_max_chars=256)
    with capture_logs() as logs:
        await middleware({"type": "lifespan"}, None, None)  # type: ignore[arg-type]

    assert seen == ["lifespan"]
    assert _access_events(logs) == []


def test_a_percent_encoded_credential_path_is_redacted(client: TestClient) -> None:
    """The router matches the decoded path, and so does the redaction: an encoded prefix does not leak the token."""
    with capture_logs() as logs:
        client.post("/h%6Fok/tok-enc-1")

    (event,) = _access_events(logs)
    assert event["url.path"] == "/hook/{webhook_id}"
    assert "tok-enc-1" not in repr(event)


def test_a_percent_encoded_signature_key_is_still_redacted(client: TestClient) -> None:
    """Keys are decoded before the signature match, and the logged key keeps the spelling sent."""
    with capture_logs() as logs:
        client.get("/items/1?X-Amz-Sign%61ture=secret-1&page=2")

    (event,) = _access_events(logs)
    assert event["url.query"] == "X-Amz-Sign%61ture=REDACTED&page=2"
    assert "secret-1" not in repr(event)


def test_a_signature_key_on_a_credential_route_logs_redacted(client: TestClient) -> None:
    """On a credential route every value is dropped, and a signature key still says REDACTED, as on any path."""
    with capture_logs() as logs:
        client.post("/hook/tok-sig-1?sig=secret-2&mode=y")

    (event,) = _access_events(logs)
    assert event["url.query"] == "sig=REDACTED&mode="
    assert "secret-2" not in repr(event)


async def test_an_exception_after_the_response_started_keeps_the_status_sent() -> None:
    """Once headers are sent the client has that status, so the event keeps it and marks the failure with error.type."""

    async def fails_mid_body(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"a", "more_body": True})
        raise RuntimeError("stream broke")

    middleware = AccessLogMiddleware(fails_mid_body, redacted_route_templates=TEMPLATES, user_agent_max_chars=256)
    with capture_logs() as logs, pytest.raises(RuntimeError):
        await middleware(_scope(), _receive, _discard)

    (event,) = _access_events(logs)
    assert event["http.response.status_code"] == 200
    assert event["error.type"] == "RuntimeError"


def test_the_requesters_address_is_readable_inside_the_request_and_cleared_after(client: TestClient) -> None:
    """The entry point audits a link it makes with the requester's address, so the request carries it, and only it."""
    response = client.get("/source")

    assert response.json() == {"address": "testclient"}
    assert current_source_address() is None
