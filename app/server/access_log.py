"""One ``http_request_completed`` event per HTTP request, with OpenTelemetry HTTP field names.

The middleware sits just inside the request id middleware, so the event carries ``request_id``
and its duration covers every other middleware and the app. Field names are the
OpenTelemetry HTTP server attributes as flat dotted keys (decisions/observability.md);
the duration follows the ``<what>_duration_s`` rule and runs until the last body chunk is sent.

Every status logs at INFO; an exact liveness hit (GET on /version or /health, 200, no query
string) logs at DEBUG (decisions/health-checks.md). A path under a credential route template
logs as the template with its query keys only, and OpenTelemetry's signature query keys log
their values as ``REDACTED`` on any path, keys compared decoded. An unhandled exception logs
``error.type`` and no traceback, with status 500 when no response had started (else the status
already sent, which the client has), then propagates: Starlette's server error middleware answers
it and the server logs the traceback once (decisions/errors-and-http.md).

uvicorn's own access line is turned off by the logging pipeline (infrastructure/logging/setup.py).
"""

import time
from collections.abc import Iterable
from typing import Any, Final
from urllib.parse import unquote_plus

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from infrastructure.logging.paths import redact_path
from server.request_source import reset_source_address, set_source_address

ACCESS_EVENT: Final = "http_request_completed"
LIVENESS_PATHS: Final = frozenset({"/version", "/health"})

# OpenTelemetry's known methods (RFC 9110, PATCH and QUERY); any other logs as _OTHER.
_KNOWN_METHODS: Final = frozenset({"CONNECT", "DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT", "QUERY", "TRACE"})
# OpenTelemetry's default url.query keys whose values are redacted; matched case-sensitively.
_SIGNATURE_KEYS: Final = frozenset(
    {"AWSAccessKeyId", "Signature", "sig", "X-Amz-Credential", "X-Amz-Security-Token", "X-Amz-Signature", "X-Goog-Signature"}
)
_DURATION_DIGITS: Final = 3

logger = structlog.get_logger(__name__)


class AccessLogMiddleware:
    """Log one access event per HTTP request; other scopes pass through unchanged."""

    def __init__(self, app: ASGIApp, *, redacted_route_templates: Iterable[str], user_agent_max_chars: int) -> None:
        self.app = app
        self.redacted_route_templates = tuple(redacted_route_templates)
        self.user_agent_max_chars = user_agent_max_chars

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status: int | None = None
        finished: float | None = None
        error_type: str | None = None

        async def send_and_observe(message: Message) -> None:
            nonlocal status, finished
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                finished = time.perf_counter()

        client = scope.get("client")
        token = set_source_address(client[0] if client else None)
        try:
            await self.app(scope, receive, send_and_observe)
        except Exception as error:
            error_type = type(error).__qualname__
            if status is None:
                status = 500
            raise
        finally:
            reset_source_address(token)
            duration = (finished if finished is not None else time.perf_counter()) - started
            self._log(scope, status, round(duration, _DURATION_DIGITS), error_type)

    def _log(self, scope: Scope, status: int | None, duration: float, error_type: str | None) -> None:
        method = str(scope["method"])
        path = str(scope["path"])
        query = bytes(scope.get("query_string", b"")).decode("latin-1")
        fields: dict[str, Any] = {"url.scheme": scope.get("scheme", "http")}
        if method in _KNOWN_METHODS:
            fields["http.request.method"] = method
        else:
            fields["http.request.method"] = "_OTHER"
            fields["http.request.method_original"] = method
        logged_path, logged_query = _logged_target(path, query, self.redacted_route_templates)
        fields["url.path"] = logged_path
        if logged_query:
            fields["url.query"] = logged_query
        route = scope.get("route")
        route_path = getattr(route, "path", None)
        if isinstance(route_path, str):
            fields["http.route"] = route_path
        if status is not None:
            fields["http.response.status_code"] = status
        if error_type is not None:
            fields["error.type"] = error_type
        client = scope.get("client")
        if client:
            fields["client.address"] = client[0]
        fields["network.protocol.version"] = scope.get("http_version", "1.1")
        user_agent = _header(scope, b"user-agent")
        if user_agent is not None:
            fields["user_agent.original"] = user_agent[: self.user_agent_max_chars]
        fields["http_request_duration_s"] = duration

        is_liveness = method == "GET" and path in LIVENESS_PATHS and status == 200 and not query
        if is_liveness:
            logger.debug(ACCESS_EVENT, **fields)
        else:
            logger.info(ACCESS_EVENT, **fields)


def _logged_target(path: str, query: str, templates: tuple[str, ...]) -> tuple[str, str]:
    """The path and query as logged: a credential route's template with query keys only, else signature values redacted."""
    target = f"{path}?{query}" if query else path
    redacted = redact_path(target, templates)
    if redacted != target:
        logged_path, _separator, logged_query = redacted.partition("?")
        return logged_path, _redact_signatures(logged_query)
    return path, _redact_signatures(query)


def _redact_signatures(query: str) -> str:
    """Log REDACTED as the value of each signature key, matched on the decoded key and kept as sent."""
    if not query:
        return query
    pairs = []
    for pair in query.split("&"):
        key, separator, _value = pair.partition("=")
        pairs.append(f"{key}=REDACTED" if separator and unquote_plus(key) in _SIGNATURE_KEYS else pair)
    return "&".join(pairs)


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", ()):
        if key == name:
            return bytes(value).decode("latin-1")
    return None
