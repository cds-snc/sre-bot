"""The host's problem handlers: every failure the app answers is RFC 9457 problem details.

Three handlers are installed. ``OperationFailed`` renders through ``problem_for``. A
request that fails validation answers 422 with an ``errors`` member built from each
failure's location, message and type only: the caller's input and the validator's
context are never read, so the answer neither echoes the request nor walks its nesting.
An exception no other handler maps answers a generic 500; Starlette then re-raises it
to the server, which logs it once with its traceback and this request's id, so the
handler adds no line of its own.

The request id comes from the request_id middleware's contextvars binding, so the
body's ``request_id`` equals the echoed X-Request-ID. A 4xx is the caller's to act on
and is not logged here (a denial is logged where it is decided); an ``OperationFailed``
5xx is logged once with its error code and operator message, which never reach the wire.
"""

from collections.abc import Callable, Mapping, Sequence
from http import HTTPStatus
from typing import Any, Final, get_args
from urllib.parse import quote

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic_core.core_schema import ErrorType

from contracts.http import PROBLEM_MEDIA_TYPE, OperationFailed, Problem, problem_for
from contracts.http.problem import PROBLEM_SCHEMA
from server.configuration import ServerSettings
from server.request_id import REQUEST_ID_HEADER

logger = structlog.get_logger(__name__)

_BAD_GATEWAY = 502
_PARAMETER_LOCATIONS: Final = frozenset({"query", "path", "header", "cookie"})
# A pointer keeps its first segments, each cut short, so a failure deep in a large body stays a short line.
_POINTER_SEGMENTS: Final = 10
_SEGMENT_CHARS: Final = 64
_JSON_INVALID: Final = "json_invalid"
# Pydantic builds a known type's message from a template and the schema's constraints. These
# types put a caller-supplied value or a validator's own text in it, and a type Pydantic does not
# define is an app's custom error with its own text, so their message is replaced.
_MESSAGE_FROM_SCHEMA: Final = frozenset(get_args(ErrorType)) - {
    "value_error",
    "assertion_error",
    "union_tag_invalid",
    "get_attribute_error",
    "no_such_attribute",
}
_FIXED_DETAIL: Final = "The value is not valid."
# RFC 3986 pchar beyond the unreserved characters quote() always keeps; anything else in a segment is percent-encoded.
_FRAGMENT_SAFE: Final = "!$&'()*+,;=:@"
_UNCAUGHT_DETAIL: Final = "The server could not complete the request."
_DEFAULT_MAX_VALIDATION_ERRORS: Final[int] = ServerSettings.model_fields["max_validation_errors"].default

_FAILURE_FIELDS: Final[Mapping[str, Any]] = {
    "detail": {
        "type": "string",
        "description": "English explanation of this failure; a fixed sentence when the validator's message could carry the value.",
    },
    "type": {"type": "string", "description": "The validator's error type, such as missing or int_parsing."},
}
_FAILURE_SCHEMA: Final[Mapping[str, Any]] = {
    "oneOf": [
        {
            "type": "object",
            "title": "BodyFailure",
            "required": ["detail", "type", "pointer"],
            "properties": {
                **_FAILURE_FIELDS,
                "pointer": {
                    "type": "string",
                    "description": "JSON Pointer to the failing body member, in URI fragment form (#/field/0).",
                },
            },
        },
        {
            "type": "object",
            "title": "ParameterFailure",
            "required": ["detail", "type", "location", "parameter"],
            "properties": {
                **_FAILURE_FIELDS,
                "location": {
                    "type": "string",
                    "enum": sorted(_PARAMETER_LOCATIONS),
                    "description": "Where the failing parameter was sent.",
                },
                "parameter": {"type": "string", "description": "Name of the failing parameter."},
            },
        },
    ],
}


def install_problem_handler(app: FastAPI, *, max_validation_errors: int = _DEFAULT_MAX_VALIDATION_ERRORS) -> None:
    """Answer OperationFailed, validation failures and uncaught exceptions as application/problem+json."""
    app.add_exception_handler(OperationFailed, _render_operation_failed)
    app.add_exception_handler(RequestValidationError, _validation_renderer(max_validation_errors))
    app.add_exception_handler(Exception, _render_uncaught)
    app.openapi = _with_validation_problems(app, app.openapi)  # type: ignore[method-assign]


async def _render_operation_failed(_request: Request, error: Exception) -> Response:
    if not isinstance(error, OperationFailed):
        raise error
    problem = problem_for(error.result, request_id=_request_id(), detail=error.detail)
    if problem.status >= 500:
        log = logger.error if problem.status == _BAD_GATEWAY else logger.warning
        log(
            "operation_failed",
            status=problem.status,
            error_code=error.result.error_code,
            operator_message=error.result.message,
            exc_info=error.result.cause,
        )
    return _respond(problem, problem.body())


def _validation_renderer(max_errors: int) -> Callable[[Request, Exception], Any]:
    async def render(_request: Request, error: Exception) -> Response:
        if not isinstance(error, RequestValidationError):
            raise error
        problem = _status_problem(HTTPStatus.UNPROCESSABLE_CONTENT, None)
        failures = [_failure(entry) for entry in error.errors()[:max_errors]]
        return _respond(problem, {**problem.body(), "errors": failures})

    return render


async def _render_uncaught(_request: Request, _error: Exception) -> Response:
    # Starlette's outermost middleware sends this answer directly, past the request_id
    # middleware's header hook, so the id header is set here.
    request_id = _request_id()
    problem = _status_problem(HTTPStatus.INTERNAL_SERVER_ERROR, _UNCAUGHT_DETAIL)
    extra = () if request_id is None else ((REQUEST_ID_HEADER, request_id),)
    return _respond(problem, problem.body(), extra)


def _failure(error: Mapping[str, Any]) -> dict[str, str]:
    """One errors entry from a validator failure, read only from its loc, msg and type."""
    error_type = str(error.get("type", ""))
    detail = str(error.get("msg", "")) if error_type in _MESSAGE_FROM_SCHEMA else _FIXED_DETAIL
    failure = {"detail": detail, "type": error_type}
    loc: Sequence[Any] = error.get("loc") or ()
    if loc and loc[0] in _PARAMETER_LOCATIONS:
        failure["location"] = str(loc[0])
        failure["parameter"] = _segment(loc[1]) if len(loc) > 1 else ""
    elif failure["type"] == _JSON_INVALID:
        # FastAPI puts the decoder's character offset in loc; the failure is the whole body.
        failure["pointer"] = "#"
    else:
        failure["pointer"] = _pointer(loc[1:] if loc and loc[0] == "body" else loc)
    return failure


def _pointer(segments: Sequence[Any]) -> str:
    # RFC 6901 escaping, then its section 6 URI fragment form, as RFC 9457's errors example uses.
    escaped = (_segment(segment).replace("~", "~0").replace("/", "~1") for segment in segments[:_POINTER_SEGMENTS])
    return "#" + "".join(f"/{quote(segment, safe=_FRAGMENT_SAFE)}" for segment in escaped)


def _segment(segment: object) -> str:
    return str(segment)[:_SEGMENT_CHARS]


def _status_problem(status: HTTPStatus, detail: str | None) -> Problem:
    slug = status.phrase.lower().replace(" ", "-")
    return Problem(f"urn:problem:{slug}", status.phrase, status, detail, _request_id())


def _request_id() -> str | None:
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    return request_id if isinstance(request_id, str) else None


def _respond(problem: Problem, body: dict[str, object], extra: tuple[tuple[str, str], ...] = ()) -> Response:
    # title and detail are English; a client words the answer from type (decisions/errors-and-http.md).
    headers = {**dict(problem.headers), **dict(extra), "Content-Language": "en"}
    return JSONResponse(body, status_code=problem.status, headers=headers, media_type=PROBLEM_MEDIA_TYPE)


def _with_validation_problems(app: FastAPI, build: Callable[[], dict[str, Any]]) -> Callable[[], dict[str, Any]]:
    """Wrap the OpenAPI builder so every documented 422 is the validation problem, not FastAPI's own body."""

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        document = build()
        schema = {
            **PROBLEM_SCHEMA,
            "title": "ValidationProblem",
            "required": [*PROBLEM_SCHEMA["required"], "errors"],
            "properties": {
                **PROBLEM_SCHEMA["properties"],
                "errors": {
                    "type": "array",
                    "items": dict(_FAILURE_SCHEMA),
                    "description": "Each failure, in the validator's order; at most the server's configured cap.",
                },
            },
        }
        for operations in document.get("paths", {}).values():
            for operation in operations.values():
                response = operation.get("responses", {}).get("422") if isinstance(operation, dict) else None
                if response is not None:
                    response["content"] = {PROBLEM_MEDIA_TYPE: {"schema": schema}}
        schemas = document.get("components", {}).get("schemas", {})
        for name in ("HTTPValidationError", "ValidationError"):
            schemas.pop(name, None)
        app.openapi_schema = document
        return document

    return openapi
