"""The request_id middleware: one correlation id per HTTP request (decisions/observability.md Correlation).

The id is a valid inbound ``X-Request-ID``, else the trace-id of a valid W3C ``traceparent``,
else a generated UUIDv4; a malformed inbound value is replaced, never cleaned up. It is bound
in structlog's contextvars as ``request_id`` for every log line of the request, including
uvicorn's access line, which uvicorn writes inside the response's ``send``, and it is echoed
in the ``X-Request-ID`` response header. It is correlation only, never an idempotency key.

A pure ASGI middleware, so the endpoint runs in the same task and sees the binding.
Validation is linear and uses no regular expression (decisions/security.md Request limits).
"""

import uuid
from string import ascii_letters, digits, hexdigits

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "x-request-id"
_REQUEST_ID_HEADER = REQUEST_ID_HEADER.encode()
_TRACEPARENT_HEADER = b"traceparent"

_ID_CHARACTERS = frozenset(ascii_letters + digits + "._:@-")
_LOWER_HEX = frozenset(digits + hexdigits.lower())
_TRACEPARENT_VERSION = "00"
_TRACEPARENT_INVALID_VERSION = "ff"
_TRACEPARENT_LENGTH = 55  # 2 + 1 + 32 + 1 + 16 + 1 + 2


def _valid_request_id(value: str, max_chars: int) -> bool:
    return 0 < len(value) <= max_chars and all(character in _ID_CHARACTERS for character in value)


def _lower_hex(value: str) -> bool:
    return all(character in _LOWER_HEX for character in value)


def _trace_id(traceparent: str) -> str | None:
    """The trace-id of a valid traceparent, or None when any field is invalid (W3C Trace Context).

    Version 00 is exactly 55 characters. A higher version other than ff is parsed by its first
    55 characters, which must be followed by the end of the value or a dash.
    """
    version = traceparent[:2]
    if len(version) != 2 or not _lower_hex(version) or version == _TRACEPARENT_INVALID_VERSION:
        return None
    if version == _TRACEPARENT_VERSION:
        well_sized = len(traceparent) == _TRACEPARENT_LENGTH
    else:
        rest = traceparent[_TRACEPARENT_LENGTH:]
        well_sized = len(traceparent) >= _TRACEPARENT_LENGTH and (not rest or rest[0] == "-")
    if not well_sized:
        return None
    fields = traceparent[:_TRACEPARENT_LENGTH].split("-")
    if len(fields) != 4:
        return None
    _, trace_id, parent_id, flags = fields
    if len(trace_id) != 32 or len(parent_id) != 16 or len(flags) != 2:
        return None
    if not (_lower_hex(trace_id) and _lower_hex(parent_id) and _lower_hex(flags)):
        return None
    if trace_id == "0" * 32 or parent_id == "0" * 16:
        return None
    return trace_id


def resolve_request_id(headers: list[tuple[bytes, bytes]], max_chars: int) -> str:
    """Choose the request id from the inbound headers, generating one when none is valid."""
    inbound_id: str | None = None
    traceparent: str | None = None
    for name, value in headers:
        lowered = name.lower()
        if lowered == _REQUEST_ID_HEADER and inbound_id is None:
            inbound_id = value.decode("latin-1")
        elif lowered == _TRACEPARENT_HEADER and traceparent is None:
            traceparent = value.decode("latin-1")
    if inbound_id is not None and _valid_request_id(inbound_id, max_chars):
        return inbound_id
    if traceparent is not None and (trace_id := _trace_id(traceparent)) is not None:
        return trace_id
    return str(uuid.uuid4())


class RequestIdMiddleware:
    """Bind and echo one request id per HTTP request; other scopes pass through unchanged."""

    def __init__(self, app: ASGIApp, *, max_chars: int) -> None:
        self.app = app
        self.max_chars = max_chars

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = resolve_request_id(scope["headers"], self.max_chars)

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
            await send(message)

        tokens = structlog.contextvars.bind_contextvars(request_id=request_id)
        # The binding is left in place when an exception escapes: the server logs it in this
        # request's own task, so that line carries the id too; the task's context ends with it.
        await self.app(scope, receive, send_with_request_id)
        structlog.contextvars.reset_contextvars(**tokens)
