"""The host's one handler for OperationFailed: a failed operation answers as RFC 9457 problem details.

The request id comes from the request_id middleware's contextvars binding, so the
body's ``request_id`` equals the echoed X-Request-ID. A 4xx is the caller's to
act on and is not logged here (a denial is logged where it is decided); a 5xx is
logged once with its error code and operator message, which never reach the wire.
"""

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from contracts.http import PROBLEM_MEDIA_TYPE, OperationFailed, problem_for

logger = structlog.get_logger(__name__)

_BAD_GATEWAY = 502


def install_problem_handler(app: FastAPI) -> None:
    """Render every OperationFailed a route raises as application/problem+json."""
    app.add_exception_handler(OperationFailed, _render_operation_failed)


async def _render_operation_failed(_request: Request, error: Exception) -> Response:
    if not isinstance(error, OperationFailed):
        raise error
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    problem = problem_for(error.result, request_id=request_id, detail=error.detail)
    if problem.status >= 500:
        log = logger.error if problem.status == _BAD_GATEWAY else logger.warning
        log(
            "operation_failed",
            status=problem.status,
            error_code=error.result.error_code,
            operator_message=error.result.message,
            exc_info=error.result.cause,
        )
    # title and detail are English; a client words the answer from type (decisions/errors-and-http.md).
    headers = {**dict(problem.headers), "Content-Language": "en"}
    return JSONResponse(problem.body(), status_code=problem.status, headers=headers, media_type=PROBLEM_MEDIA_TYPE)
