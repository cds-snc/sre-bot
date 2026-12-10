"""An exception no handler maps answers a generic 500 problem details and still reaches the server's log.

The real application is built by the factory and a probe route raising an exception with
a marker message is added to it. With ``raise_server_exceptions=False`` the TestClient
returns the answer the server would send; with the default it re-raises what reaches the
server, which shows the exception is not swallowed (uvicorn logs it with its traceback
through the logging pipeline). The app's own events are captured to show the handler
adds no second line for the same exception.
"""

from collections.abc import Iterator

import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient

from contracts.http import PROBLEM_MEDIA_TYPE
from server import server

pytestmark = pytest.mark.integration

MARKER = "internal-marker-never-on-the-wire"


class ProbeFailure(RuntimeError):
    """The exception the probe route raises."""


@pytest.fixture
def app() -> Iterator[FastAPI]:
    """The real application with one route that fails."""
    application = server.create_app()

    @application.get("/probe/fails")
    async def fails() -> None:
        raise ProbeFailure(MARKER)

    yield application


def test_an_uncaught_exception_answers_a_generic_500_problem(app: FastAPI) -> None:
    response = TestClient(app, raise_server_exceptions=False).get("/probe/fails", headers={"X-Request-ID": "probe-request-0002"})

    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.headers["content-language"] == "en"
    assert response.headers["x-request-id"] == "probe-request-0002"
    assert response.json() == {
        "type": "urn:problem:internal-server-error",
        "title": "Internal Server Error",
        "status": 500,
        "detail": "The server could not complete the request.",
        "request_id": "probe-request-0002",
    }
    assert MARKER not in response.text
    assert "ProbeFailure" not in response.text


def test_the_exception_still_reaches_the_server_and_the_handler_logs_nothing_more(app: FastAPI) -> None:
    with structlog.testing.capture_logs() as events, pytest.raises(ProbeFailure, match=MARKER):
        TestClient(app).get("/probe/fails")

    assert [event for event in events if event.get("log_level") in {"error", "critical"}] == []
