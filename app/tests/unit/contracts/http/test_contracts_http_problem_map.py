"""problem_for turns every non-success OperationResult into one RFC 9457 problem.

Pure-function tests over hand-built results, no stubs. They assert the status
table of decisions/errors-and-http.md: 401 and 403 only for the caller codes,
a generic 502 for any other UNAUTHORIZED (the bot's own credential refused
upstream), the per-code rows for a permanent error, 503 with a rounded-up
Retry-After, and that neither the operator message nor an upstream code ever
reaches the body of a 5xx.
"""

import pytest

from contracts.http import OperationFailed, Problem, problem_for
from contracts.operations import ErrorCode, OperationResult, OperationStatus

pytestmark = pytest.mark.unit

REQUEST_ID = "req-1"


def _result(status: OperationStatus, code: str | None = None, retry_after: float | None = None) -> OperationResult[None]:
    return OperationResult.error(status, "operator-only message", error_code=code, retry_after=retry_after)


def _headers(problem: Problem) -> dict[str, str]:
    return dict(problem.headers)


def test_not_found_is_404_typed_by_its_code() -> None:
    problem = problem_for(_result(OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND), request_id=REQUEST_ID)

    assert problem.status == 404
    assert problem.type == "urn:problem:not-found"
    assert problem.title == "Not Found"
    assert problem.request_id == REQUEST_ID


def test_permanent_error_without_a_row_is_400() -> None:
    problem = problem_for(_result(OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_PLANNED_ACTION), request_id=REQUEST_ID)

    assert problem.status == 400
    assert problem.type == "urn:problem:invalid-planned-action"


@pytest.mark.parametrize(
    ("code", "status"),
    [
        (ErrorCode.PRECONDITION_FAILED, 412),
        (ErrorCode.PRECONDITION_REQUIRED, 428),
        (ErrorCode.INVALID_STATE, 409),
        (ErrorCode.WRITE_CONFLICT, 409),
    ],
)
def test_permanent_error_codes_with_a_row_take_its_status(code: ErrorCode, status: int) -> None:
    problem = problem_for(_result(OperationStatus.PERMANENT_ERROR, code), request_id=REQUEST_ID)

    assert problem.status == status
    assert problem.type == f"urn:problem:{code.value.lower().replace('_', '-')}"


def test_a_stored_record_the_bot_cannot_read_is_a_generic_500() -> None:
    problem = problem_for(
        _result(OperationStatus.PERMANENT_ERROR, ErrorCode.INCIDENT_RECORD_UNREADABLE), request_id=REQUEST_ID, detail="route text"
    )

    assert problem.status == 500
    assert problem.type == "urn:problem:internal-server-error"
    assert "record" not in str(problem.body()) and "route text" not in str(problem.body())


def test_missing_credentials_are_401_with_the_bare_bearer_challenge() -> None:
    problem = problem_for(_result(OperationStatus.UNAUTHORIZED, ErrorCode.CREDENTIALS_MISSING), request_id=REQUEST_ID)

    assert problem.status == 401
    assert _headers(problem) == {"WWW-Authenticate": "Bearer"}


def test_a_refused_token_is_401_with_invalid_token_and_no_description() -> None:
    problem = problem_for(_result(OperationStatus.UNAUTHORIZED, ErrorCode.TOKEN_REFUSED), request_id=REQUEST_ID)

    assert problem.status == 401
    assert _headers(problem) == {"WWW-Authenticate": 'Bearer error="invalid_token"'}


def test_a_denied_permission_is_403() -> None:
    problem = problem_for(_result(OperationStatus.UNAUTHORIZED, ErrorCode.PERMISSION_DENIED), request_id=REQUEST_ID)

    assert problem.status == 403
    assert problem.type == "urn:problem:permission-denied"
    assert _headers(problem) == {}


@pytest.mark.parametrize(
    "code",
    [ErrorCode.UNAUTHENTICATED, ErrorCode.FORBIDDEN, ErrorCode.TENANT_MISMATCH, "AccessDeniedException", "invalid_auth", None],
)
def test_any_other_unauthorized_is_a_generic_502(code: str | None) -> None:
    problem = problem_for(_result(OperationStatus.UNAUTHORIZED, code), request_id=REQUEST_ID)

    assert problem.status == 502
    assert problem.type == "urn:problem:bad-gateway"
    assert "WWW-Authenticate" not in _headers(problem)
    assert str(code) not in repr(problem.body())


def test_transient_error_is_503_with_retry_after_rounded_up() -> None:
    problem = problem_for(
        _result(OperationStatus.TRANSIENT_ERROR, ErrorCode.RATE_LIMITED, retry_after=1.2), request_id=REQUEST_ID
    )

    assert problem.status == 503
    assert problem.type == "urn:problem:service-unavailable"
    assert _headers(problem) == {"Retry-After": "2"}
    assert "RATE_LIMITED" not in repr(problem.body())


def test_transient_error_without_a_hint_has_no_retry_after() -> None:
    problem = problem_for(_result(OperationStatus.TRANSIENT_ERROR, ErrorCode.TIMEOUT), request_id=REQUEST_ID)

    assert _headers(problem) == {}


@pytest.mark.parametrize(("retry_after", "header"), [(0, "1"), (0.2, "1"), (12.3, "13")])
def test_a_caller_over_its_limit_is_429_with_retry_after_of_at_least_one_second(retry_after: float, header: str) -> None:
    problem = problem_for(
        _result(OperationStatus.PERMANENT_ERROR, ErrorCode.CALLER_RATE_LIMITED, retry_after), request_id=REQUEST_ID
    )

    assert problem.status == 429
    assert problem.type == "urn:problem:caller-rate-limited"
    assert _headers(problem) == {"Retry-After": header}


def test_an_upstream_throttle_stays_503() -> None:
    problem = problem_for(_result(OperationStatus.TRANSIENT_ERROR, ErrorCode.RATE_LIMITED, 5), request_id=REQUEST_ID)

    assert problem.status == 503
    assert _headers(problem) == {"Retry-After": "5"}


def test_a_route_detail_reaches_a_4xx_body_and_the_operator_message_never_does() -> None:
    problem = problem_for(
        _result(OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND), request_id=REQUEST_ID, detail="No such instance."
    )

    assert problem.body() == {
        "type": "urn:problem:not-found",
        "title": "Not Found",
        "status": 404,
        "detail": "No such instance.",
        "request_id": REQUEST_ID,
    }


def test_a_5xx_body_keeps_its_generic_detail_whatever_the_route_passes() -> None:
    problem = problem_for(_result(OperationStatus.TRANSIENT_ERROR), request_id=REQUEST_ID, detail="leaky internals")

    assert "leaky internals" not in repr(problem.body())
    assert "operator-only message" not in repr(problem.body())


def test_an_unregistered_code_types_the_problem_by_its_status() -> None:
    problem = problem_for(_result(OperationStatus.PERMANENT_ERROR, "403"), request_id=REQUEST_ID)

    assert problem.status == 400
    assert problem.type == "urn:problem:bad-request"


def test_a_body_without_request_id_or_detail_omits_both_members() -> None:
    problem = problem_for(_result(OperationStatus.NOT_FOUND), request_id=None)

    assert problem.body() == {"type": "urn:problem:not-found", "title": "Not Found", "status": 404}


def test_a_success_is_not_a_problem() -> None:
    with pytest.raises(ValueError):
        problem_for(OperationResult.success(), request_id=REQUEST_ID)
    with pytest.raises(ValueError):
        OperationFailed(OperationResult.success())


def test_operation_failed_carries_its_result_and_detail() -> None:
    result = _result(OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND)

    failure = OperationFailed(result, detail="No such instance.")

    assert failure.result is result
    assert failure.detail == "No such instance."


@pytest.mark.parametrize(
    ("code", "status"),
    [
        (ErrorCode.IDEMPOTENCY_KEY_MISSING, 400),
        (ErrorCode.IDEMPOTENCY_KEY_INVALID, 400),
        (ErrorCode.IDEMPOTENCY_KEY_REUSED, 422),
        (ErrorCode.IDEMPOTENCY_KEY_IN_PROGRESS, 409),
    ],
)
def test_idempotency_key_problems_take_the_draft_statuses(code: ErrorCode, status: int) -> None:
    problem = problem_for(_result(OperationStatus.PERMANENT_ERROR, code), request_id=REQUEST_ID)

    assert problem.status == status
    assert problem.type == f"urn:problem:{code.lower().replace('_', '-')}"


def test_a_key_still_running_is_409_with_retry_after() -> None:
    problem = problem_for(
        _result(OperationStatus.PERMANENT_ERROR, ErrorCode.IDEMPOTENCY_KEY_IN_PROGRESS, 1), request_id=REQUEST_ID
    )

    assert _headers(problem) == {"Retry-After": "1"}
