"""Unit tests: the real application installs the request_id middleware first, from the [server] slice.

The app is built by the factory under the ci configuration files. Responses produced by
other middleware (the body cap's 413, a CORS preflight) and by routing (a 404) must carry
X-Request-ID, which holds only when the middleware is outermost.
"""

import pytest
from fastapi.testclient import TestClient

from server import server
from server.configuration import get_server_settings
from server.request_id import RequestIdMiddleware

pytestmark = pytest.mark.unit


def test_request_id_middleware_is_first_in_the_stack():
    """The request_id middleware is the outermost user middleware, so it wraps CORS and the body cap."""
    app = server.create_app()

    assert app.user_middleware[0].cls is RequestIdMiddleware


def test_request_id_cap_comes_from_the_server_slice():
    """The middleware's length cap is [server] request_id_max_chars, 128 by default."""
    app = server.create_app()

    assert app.user_middleware[0].kwargs["max_chars"] == get_server_settings().request_id_max_chars == 128


def test_request_id_cap_can_be_overridden_from_environment(monkeypatch):
    """SERVER__REQUEST_ID_MAX_CHARS overrides the file value for the middleware."""
    monkeypatch.setenv("SERVER__REQUEST_ID_MAX_CHARS", "64")
    get_server_settings.cache_clear()
    try:
        built = server.create_app()
    finally:
        get_server_settings.cache_clear()

    assert built.user_middleware[0].kwargs["max_chars"] == 64


def test_an_oversized_body_answer_carries_x_request_id():
    """The body cap's 413 is produced inside the middleware, so it is echoed the inbound id."""
    cap = get_server_settings().max_body_bytes
    client = TestClient(server.create_app())

    response = client.post("/hook/any", content=b"x" * (cap + 1), headers={"X-Request-ID": "big-1"})

    assert response.status_code == 413
    assert response.headers["x-request-id"] == "big-1"


def test_a_cors_preflight_and_a_404_carry_x_request_id():
    """A preflight answered by CORS and an unknown path answered by routing both carry an id."""
    client = TestClient(server.create_app())

    preflight = client.options("/version", headers={"Origin": "https://x.example", "Access-Control-Request-Method": "GET"})
    missing = client.get("/no-such-route", headers={"X-Request-ID": "missing-1"})

    assert preflight.headers["x-request-id"]
    assert missing.status_code == 404
    assert missing.headers["x-request-id"] == "missing-1"
