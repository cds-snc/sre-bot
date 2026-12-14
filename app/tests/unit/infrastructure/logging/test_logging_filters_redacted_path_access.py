"""Unit tests for the uvicorn access-log path redaction filter.

A real logger carrying the filter and a capturing handler stand in for uvicorn.access. The
filter rewrites the path argument of an access record (uvicorn passes client, method, path
with query, HTTP version and status) through redact_path and never drops a record; a record
of any other shape passes untouched. Route templates are passed to the filter, not read from a file.
"""

import logging
from collections.abc import Iterator

import pytest

from infrastructure.logging.filters import LivenessAccessFilter, RedactedPathAccessFilter

pytestmark = pytest.mark.unit

TOKEN = "5e6f7a8b-9c0d-4e1f-a2b3-c4d5e6f7a8b9"


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.NOTSET)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture
def access_logger() -> Iterator[tuple[logging.Logger, _Capture]]:
    """A logger named like uvicorn's access logger with the redaction then liveness filters and a capturing handler."""
    logger = logging.getLogger("test.redacted.access")
    handler = _Capture()
    filters = [RedactedPathAccessFilter(("/hook/{webhook_id}", "/api/v1/hook/{webhook_id}")), LivenessAccessFilter()]
    logger.addHandler(handler)
    for item in filters:
        logger.addFilter(item)
    logger.propagate = False
    logger.setLevel(logging.INFO)
    yield logger, handler
    logger.removeHandler(handler)
    for item in filters:
        logger.removeFilter(item)
    logger.setLevel(logging.NOTSET)
    logger.propagate = True


def _access(logger: logging.Logger, method: str, path: str, status: int) -> None:
    logger.info('%s - "%s %s HTTP/%s" %d', "10.0.0.1:1234", method, path, "1.1", status)


@pytest.mark.parametrize(
    ("path", "rendered"),
    [
        (f"/hook/{TOKEN}", "/hook/{webhook_id}"),
        (f"/api/v1/hook/{TOKEN}?k=v", "/api/v1/hook/{webhook_id}?k="),
    ],
)
def test_access_line_for_a_hook_path_names_the_route_not_the_token(
    access_logger: tuple[logging.Logger, _Capture], path: str, rendered: str
) -> None:
    """The rendered access line carries the route template, with status, method and client unchanged."""
    logger, handler = access_logger

    _access(logger, "POST", path, 404)

    (record,) = handler.records
    assert record.getMessage() == f'10.0.0.1:1234 - "POST {rendered} HTTP/1.1" 404'
    assert TOKEN not in record.getMessage()


def test_access_line_for_another_path_is_unchanged(access_logger: tuple[logging.Logger, _Capture]) -> None:
    """A path under no prefix renders exactly as uvicorn wrote it."""
    logger, handler = access_logger

    _access(logger, "GET", "/geolocate/203.0.113.7?x=1", 200)

    (record,) = handler.records
    assert record.getMessage() == '10.0.0.1:1234 - "GET /geolocate/203.0.113.7?x=1 HTTP/1.1" 200'


def test_liveness_classification_still_applies_after_the_redaction(access_logger: tuple[logging.Logger, _Capture]) -> None:
    """A liveness probe is still re-levelled and held back at INFO when the redaction filter runs first."""
    logger, handler = access_logger

    _access(logger, "GET", "/health", 200)

    assert handler.records == []


def test_a_record_of_another_shape_passes_untouched(access_logger: tuple[logging.Logger, _Capture]) -> None:
    """A message that is not an access record keeps its arguments and is emitted."""
    logger, handler = access_logger

    logger.info("started %s", f"/hook/{TOKEN}")

    (record,) = handler.records
    assert record.args == (f"/hook/{TOKEN}",)
