"""A route raising OperationFailed answers application/problem+json through the host's handler.

A bare FastAPI app wrapped in the real request_id middleware gets the handler
installed by install_problem_handler; its routes raise OperationFailed with
hand-built results. Assertions cover the media type, the body (request_id
equal to the X-Request-ID header, never the operator message or an exception
text), the challenge and Retry-After headers, one server-side event for a 5xx
and none for a 4xx, and the documented problem schema in the OpenAPI document.
"""

import pytest
import structlog
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from slowapi.errors import RateLimitExceeded

from contracts.http import PROBLEM_MEDIA_TYPE, OperationFailed, problem_responses
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from server import server
from server.problems import install_problem_handler
from server.request_id import RequestIdMiddleware

pytestmark = pytest.mark.unit

OPERATOR_MESSAGE = "operator-only message"


def _app() -> FastAPI:
    app = FastAPI()
    install_problem_handler(app)
    app.add_middleware(RequestIdMiddleware, max_chars=128)

    @app.get("/missing", responses=problem_responses(404))
    async def missing() -> None:
        raise OperationFailed(
            OperationResult.error(OperationStatus.NOT_FOUND, OPERATOR_MESSAGE, error_code=ErrorCode.NOT_FOUND),
            detail="No such instance.",
        )

    @app.get("/refused")
    async def refused() -> None:
        raise OperationFailed(
            OperationResult.error(OperationStatus.UNAUTHORIZED, OPERATOR_MESSAGE, error_code=ErrorCode.TOKEN_REFUSED)
        )

    @app.get("/busy")
    async def busy() -> None:
        raise OperationFailed(OperationResult.transient_error(OPERATOR_MESSAGE, ErrorCode.RATE_LIMITED, retry_after=30))

    @app.get("/upstream")
    async def upstream() -> None:
        raise OperationFailed(
            OperationResult.error(OperationStatus.UNAUTHORIZED, OPERATOR_MESSAGE, error_code=ErrorCode.UNAUTHENTICATED)
        )

    return app


def test_a_client_problem_renders_as_problem_json_with_the_request_id() -> None:
    response = TestClient(_app()).get("/missing", headers={"X-Request-ID": "req-42"})

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.headers["content-language"] == "en"
    assert response.headers["x-request-id"] == "req-42"
    assert response.json() == {
        "type": "urn:problem:not-found",
        "title": "Not Found",
        "status": 404,
        "detail": "No such instance.",
        "request_id": "req-42",
    }


def test_a_refused_token_carries_the_invalid_token_challenge() -> None:
    response = TestClient(_app()).get("/refused")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Bearer error="invalid_token"'
    assert response.json()["request_id"] == response.headers["x-request-id"]


def test_a_transient_failure_is_503_with_retry_after_and_no_operator_text() -> None:
    response = TestClient(_app()).get("/busy")

    assert response.status_code == 503
    assert response.headers["retry-after"] == "30"
    assert OPERATOR_MESSAGE not in response.text
    assert "RATE_LIMITED" not in response.text


def test_the_bots_refused_credential_is_a_generic_502_without_a_challenge() -> None:
    response = TestClient(_app()).get("/upstream")

    assert response.status_code == 502
    assert "www-authenticate" not in response.headers
    assert "UNAUTHENTICATED" not in response.text


def test_a_5xx_is_logged_once_with_its_code_and_a_4xx_is_not_logged() -> None:
    client = TestClient(_app())

    with structlog.testing.capture_logs() as events:
        client.get("/missing")
        client.get("/upstream")

    failures = [event for event in events if event["event"] == "operation_failed"]
    assert len(failures) == 1
    assert failures[0]["status"] == 502
    assert failures[0]["error_code"] == "UNAUTHENTICATED"
    assert failures[0]["log_level"] == "error"


def test_openapi_documents_the_problem_media_type_and_fields() -> None:
    document = _app().openapi()

    content = document["paths"]["/missing"]["get"]["responses"]["404"]["content"]
    schema = content[PROBLEM_MEDIA_TYPE]["schema"]
    assert set(schema["required"]) == {"type", "title", "status"}
    assert all(field.get("description") for field in schema["properties"].values())


def test_the_real_application_installs_the_problem_handlers_and_nothing_else_changes() -> None:
    """create_app adds OperationFailed and uncaught-exception handlers and replaces the validation one; rate-limit and HTTP errors keep theirs."""
    handlers = server.create_app().exception_handlers
    defaults = FastAPI().exception_handlers

    assert set(handlers) == {*defaults, RateLimitExceeded, OperationFailed, Exception}
    assert handlers[RequestValidationError] is not defaults[RequestValidationError]
