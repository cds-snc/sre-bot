"""The server refuses a request body past its ceiling on every route, by the bytes it receives.

The real application is built by the factory with a small ceiling set in the environment,
and a route that declares a body and one that streams it are added to it. Requests go in as raw ASGI events, so a test controls the Content-Length header and
each chunk, and counts how many chunks the server took.
"""

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi import Body, FastAPI, Request

from server import server
from server.configuration import get_server_settings

pytestmark = pytest.mark.integration

CEILING = 1_024
CHUNK = 256


@dataclass
class Probe:
    """The application under test, what its routes did, and what one request took and got."""

    app: FastAPI
    finished: list[str] = field(default_factory=list)
    streamed: int = 0
    chunks_taken: int = 0
    status: int | None = None

    def post(self, path: str, size: int, *, content_length: str | None = None) -> int | None:
        """Send ``size`` bytes in chunks, with the Content-Length given or none, and return the status."""
        chunks = [b"1" * min(CHUNK, size - start) for start in range(0, size, CHUNK)] or [b""]
        headers = [(b"host", b"testserver"), (b"content-type", b"application/json")]
        if content_length is not None:
            headers.append((b"content-length", content_length.encode()))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "root_path": "",
            "query_string": b"",
            "headers": headers,
            "client": ("203.0.113.7", 1234),
            "server": ("testserver", 80),
        }

        async def receive() -> dict[str, Any]:
            self.chunks_taken += 1
            return {"type": "http.request", "body": chunks.pop(0), "more_body": bool(chunks)}

        async def send(message: Any) -> None:
            if message["type"] == "http.response.start":
                self.status = message["status"]

        asyncio.run(self.app(scope, receive, send))
        return self.status


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> Iterator[Probe]:
    """The application with a small ceiling and two routes outside the webhook paths."""
    monkeypatch.setenv("SERVER__MAX_BODY_BYTES", str(CEILING))
    get_server_settings.cache_clear()
    app = server.create_app()
    result = Probe(app)

    @app.post("/probe/declares")
    def declares(payload: int = Body(...)) -> None:
        result.finished.append("declares")

    @app.post("/probe/streams")
    async def streams(request: Request) -> None:
        async for chunk in request.stream():
            result.streamed += len(chunk)
        result.finished.append("streams")

    yield result
    get_server_settings.cache_clear()


@pytest.mark.parametrize("path", ["/probe/declares", "/probe/streams"])
def test_a_declared_length_past_the_ceiling_answers_413_with_the_body_never_read(probe: Probe, path: str) -> None:
    assert probe.post(path, CEILING + 1, content_length=str(CEILING + 1)) == 413
    assert probe.chunks_taken == 0
    assert probe.finished == []


def test_a_chunked_body_past_the_ceiling_answers_413_and_a_route_that_declares_a_body_never_runs(probe: Probe) -> None:
    assert probe.post("/probe/declares", CEILING * 4) == 413
    assert probe.finished == []
    assert probe.chunks_taken == CEILING // CHUNK + 1


def test_a_route_that_streams_stops_at_the_ceiling(probe: Probe) -> None:
    assert probe.post("/probe/streams", CEILING * 4) == 413
    assert probe.finished == []
    assert probe.streamed == CEILING
    assert probe.chunks_taken == CEILING // CHUNK + 1


@pytest.mark.parametrize("content_length", ["10", "not-a-number"])
def test_a_wrong_content_length_does_not_lift_the_ceiling(probe: Probe, content_length: str) -> None:
    """An understated or malformed header is no limit; the bytes received are counted."""
    assert probe.post("/probe/streams", CEILING + 1, content_length=content_length) == 413
    assert probe.finished == []


@pytest.mark.parametrize("content_length", [None, str(CEILING)])
def test_a_body_at_the_ceiling_is_served(probe: Probe, content_length: str | None) -> None:
    assert probe.post("/probe/streams", CEILING, content_length=content_length) == 200
    assert probe.streamed == CEILING
