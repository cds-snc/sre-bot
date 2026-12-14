"""Logging filters.

LivenessAccessFilter classifies the exact liveness probes on the uvicorn access
logger as DEBUG without ever dropping them (decisions/health-checks.md).
"""

import logging
from collections.abc import Iterable

from infrastructure.logging.paths import redact_path

LIVENESS_PATHS = frozenset({"/version", "/health"})
_ACCESS_ARGS_LENGTH = 5  # client, method, path (with query), http version, status


def _is_liveness_hit(args: object) -> bool:
    """True for a successful GET on exactly a liveness path with no query string."""
    if not isinstance(args, tuple) or len(args) != _ACCESS_ARGS_LENGTH:
        return False
    _client, method, path, _version, status = args
    return method == "GET" and path in LIVENESS_PATHS and status == 200


class LivenessAccessFilter(logging.Filter):
    """Re-level exact liveness access lines to DEBUG; every other record passes unchanged.

    Attach it to the logger, not a handler: a handler without a level would still emit
    the re-levelled record when DEBUG is off. A liveness record is emitted only when
    its logger has DEBUG enabled, so nothing is lost once DEBUG is switched on.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if not _is_liveness_hit(record.args):
            return True
        record.levelno = logging.DEBUG
        record.levelname = logging.getLevelName(logging.DEBUG)
        return logging.getLogger(record.name).isEnabledFor(logging.DEBUG)


class RedactedPathAccessFilter(logging.Filter):
    """Rewrite an access record's path to its route template when the route's last segment is a credential.

    uvicorn passes the path with its query string as the third of five arguments; a record of
    any other shape passes untouched, and no record is ever dropped. Attach it to the logger
    before LivenessAccessFilter, so every handler sees the rewritten path (decisions/observability.md).
    """

    def __init__(self, templates: Iterable[str]) -> None:
        super().__init__()
        self.templates = tuple(templates)

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) == _ACCESS_ARGS_LENGTH and isinstance(args[2], str):
            record.args = (args[0], args[1], redact_path(args[2], self.templates), args[3], args[4])
        return True
