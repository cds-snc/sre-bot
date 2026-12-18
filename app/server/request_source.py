"""The requester's address for the HTTP request being served, set by the access log middleware.

uvicorn derives the address from the load balancer's forwarded header (decisions/security.md). It
is read only where an audit record must name it (decisions/observability.md, Audit records) and is
never bound to log lines: the access event is its one log.
"""

from contextvars import ContextVar, Token

_source_address: ContextVar[str | None] = ContextVar("request_source_address", default=None)


def current_source_address() -> str | None:
    """The address of the HTTP request this code serves; ``None`` outside one."""
    return _source_address.get()


def set_source_address(address: str | None) -> Token[str | None]:
    """Set the address for the request about to be served; returns the token ``reset_source_address`` takes."""
    return _source_address.set(address)


def reset_source_address(token: Token[str | None]) -> None:
    """Restore the address the request found."""
    _source_address.reset(token)
