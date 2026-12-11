"""Process-wide logging state that a real ``configure_logging`` call changes, saved and restored.

Tests that build the production logging pipeline wrap themselves in ``preserved_logging_state``
so the root handler and level, the uvicorn loggers, ``sys.excepthook``, warnings capture and
structlog's configuration are back as they were when the test ends.
"""

import logging
import sys
import warnings
from collections.abc import Iterator
from contextlib import contextmanager

import structlog

_UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "uvicorn.asgi")


@contextmanager
def preserved_logging_state() -> Iterator[None]:
    """Save the logging state on entry and restore it on exit."""
    root = logging.getLogger()
    saved_root = (root.handlers[:], root.level)
    uvicorn_loggers = [logging.getLogger(name) for name in _UVICORN_LOGGERS]
    saved_uvicorn = [(item, item.handlers[:], item.propagate, item.level, item.filters[:]) for item in uvicorn_loggers]
    saved_hook = sys.excepthook
    saved_showwarning = warnings.showwarning
    saved_config = structlog.get_config()
    try:
        yield
    finally:
        root.handlers, root.level = saved_root
        for item, handlers, propagate, level, filters in saved_uvicorn:
            item.handlers, item.propagate, item.filters = handlers, propagate, filters
            item.setLevel(level)
        sys.excepthook = saved_hook
        logging.captureWarnings(False)
        warnings.showwarning = saved_showwarning
        structlog.reset_defaults()
        structlog.configure(**saved_config)
