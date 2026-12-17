"""RFC 9457 problem details: how a failed operation reads on the wire.

``problem_for`` is the one status map of decisions/errors-and-http.md, total over
``OperationStatus``. Only the caller codes reach 401 and 403: a missing credential,
a refused token, a denied permission. Any other UNAUTHORIZED result is the bot's own
credential or configuration refused upstream, which the caller cannot fix, so it is a
generic 502. Likewise CALLER_RATE_LIMITED is the caller over the bot's own limit, a 429,
while RATE_LIMITED is an upstream throttling the bot, a 503. A 5xx never carries the error code, the operator message or the route's
detail. ``title`` and ``detail`` are English protocol text; a client words the answer
for its users from ``type``.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from types import MappingProxyType
from typing import Any, Final, assert_never

from contracts.operations import ErrorCode, OperationResult, OperationStatus

PROBLEM_MEDIA_TYPE: Final = "application/problem+json"

# RFC 6750 3.1: the bare challenge when no credential was sent, invalid_token when one
# was refused, and never an error_description, so the answer does not say which check failed.
CALLER_CHALLENGES: Final[Mapping[str, str]] = MappingProxyType(
    {
        ErrorCode.CREDENTIALS_MISSING: "Bearer",
        ErrorCode.TOKEN_REFUSED: 'Bearer error="invalid_token"',
    }
)
CALLER_FORBIDDEN_CODES: Final = frozenset({ErrorCode.PERMISSION_DENIED})

# A permanent error is 400 unless its code has a row here; a row is a reviewed one-line change.
# A stored record the bot cannot read is its own fault, so it is a generic 500.
# A state that forbids the action, or a write that lost its guard after its bounded re-read, is 409.
# Idempotency-Key (draft-ietf-httpapi-idempotency-key-header-09 2.7): a key reused with another body is 422,
# one whose first request is still running is 409; a missing or unreadable key keeps the default 400.
PERMANENT_ERROR_STATUS: Final[Mapping[str, HTTPStatus]] = MappingProxyType(
    {
        ErrorCode.PRECONDITION_FAILED: HTTPStatus.PRECONDITION_FAILED,
        ErrorCode.PRECONDITION_REQUIRED: HTTPStatus.PRECONDITION_REQUIRED,
        ErrorCode.INVALID_STATE: HTTPStatus.CONFLICT,
        ErrorCode.WRITE_CONFLICT: HTTPStatus.CONFLICT,
        ErrorCode.CALLER_RATE_LIMITED: HTTPStatus.TOO_MANY_REQUESTS,
        ErrorCode.INCIDENT_RECORD_UNREADABLE: HTTPStatus.INTERNAL_SERVER_ERROR,
        ErrorCode.IDEMPOTENCY_KEY_REUSED: HTTPStatus.UNPROCESSABLE_CONTENT,
        ErrorCode.IDEMPOTENCY_KEY_IN_PROGRESS: HTTPStatus.CONFLICT,
    }
)

_SERVER_DETAIL: Final[Mapping[HTTPStatus, str]] = MappingProxyType(
    {
        HTTPStatus.INTERNAL_SERVER_ERROR: "The server could not complete the request.",
        HTTPStatus.BAD_GATEWAY: "A service this request depends on refused the bot's request.",
        HTTPStatus.SERVICE_UNAVAILABLE: "The service is temporarily unavailable; try again later.",
    }
)

PROBLEM_SCHEMA: Final[Mapping[str, Any]] = MappingProxyType(
    {
        "title": "Problem",
        "type": "object",
        "required": ["type", "title", "status"],
        "properties": {
            "type": {"type": "string", "description": "Stable URN naming the problem type, urn:problem:<slug>."},
            "title": {"type": "string", "description": "Short English summary of the problem type."},
            "status": {"type": "integer", "description": "The HTTP status code of this answer."},
            "detail": {"type": "string", "description": "English explanation of this occurrence, when there is one."},
            "request_id": {"type": "string", "description": "Correlation id of the request, as in X-Request-ID."},
        },
    }
)


@dataclass(frozen=True, slots=True)
class Problem:
    """One problem answer: the body members and the headers that go with them."""

    type: str
    title: str
    status: int
    detail: str | None
    request_id: str | None
    headers: tuple[tuple[str, str], ...] = ()

    def body(self) -> dict[str, object]:
        """The application/problem+json members; an absent detail or request id is omitted."""
        body: dict[str, object] = {"type": self.type, "title": self.title, "status": self.status}
        if self.detail is not None:
            body["detail"] = self.detail
        if self.request_id is not None:
            body["request_id"] = self.request_id
        return body


def problem_for(result: OperationResult[Any], *, request_id: str | None, detail: str | None = None) -> Problem:
    """Map a non-success result to its problem; ``detail`` is the route's caller-facing text for a 4xx.

    Raises:
        ValueError: The result is a success, which is not a problem.
    """
    code = result.error_code
    match result.status:
        case OperationStatus.SUCCESS:
            raise ValueError("a successful result is not a problem")
        case OperationStatus.NOT_FOUND:
            return _client_problem(HTTPStatus.NOT_FOUND, code, request_id, detail)
        case OperationStatus.PERMANENT_ERROR:
            status = PERMANENT_ERROR_STATUS.get(code, HTTPStatus.BAD_REQUEST) if code else HTTPStatus.BAD_REQUEST
            if status is HTTPStatus.INTERNAL_SERVER_ERROR:
                return _server_problem(status, request_id)
            retryable = status is HTTPStatus.TOO_MANY_REQUESTS or code == ErrorCode.IDEMPOTENCY_KEY_IN_PROGRESS
            headers = _retry_after(result, at_least=1) if retryable else ()
            return _client_problem(status, code, request_id, detail, headers)
        case OperationStatus.UNAUTHORIZED:
            challenge = CALLER_CHALLENGES.get(code) if code else None
            if challenge is not None:
                return _client_problem(HTTPStatus.UNAUTHORIZED, code, request_id, detail, (("WWW-Authenticate", challenge),))
            if code in CALLER_FORBIDDEN_CODES:
                return _client_problem(HTTPStatus.FORBIDDEN, code, request_id, detail)
            return _server_problem(HTTPStatus.BAD_GATEWAY, request_id)
        case OperationStatus.TRANSIENT_ERROR:
            return _server_problem(HTTPStatus.SERVICE_UNAVAILABLE, request_id, _retry_after(result, at_least=0))
        case _:
            assert_never(result.status)


def problem_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses=`` entries documenting each status as application/problem+json."""
    return {
        status: {
            "description": HTTPStatus(status).phrase,
            "content": {PROBLEM_MEDIA_TYPE: {"schema": dict(PROBLEM_SCHEMA)}},
        }
        for status in statuses
    }


def _retry_after(result: OperationResult[Any], *, at_least: int) -> tuple[tuple[str, str], ...]:
    if result.retry_after is None:
        return ()
    return (("Retry-After", str(max(at_least, math.ceil(result.retry_after)))),)


def _slug(text: str) -> str:
    return text.lower().replace("_", "-").replace(" ", "-")


def _client_problem(
    status: HTTPStatus,
    code: str | None,
    request_id: str | None,
    detail: str | None,
    headers: tuple[tuple[str, str], ...] = (),
) -> Problem:
    # Only a registered code names the type: an upstream's raw code never reaches the caller.
    slug = _slug(code) if code is not None and code in ErrorCode.__members__ else _slug(status.phrase)
    return Problem(f"urn:problem:{slug}", status.phrase, status, detail, request_id, headers)


def _server_problem(status: HTTPStatus, request_id: str | None, headers: tuple[tuple[str, str], ...] = ()) -> Problem:
    return Problem(f"urn:problem:{_slug(status.phrase)}", status.phrase, status, _SERVER_DETAIL[status], request_id, headers)
