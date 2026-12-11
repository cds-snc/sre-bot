"""Fixtures for infrastructure.logging tests."""

from collections.abc import Iterator
from unittest.mock import Mock

import pytest

from contracts.configuration import HostInfo
from tests.fixtures.logging_state import preserved_logging_state


@pytest.fixture
def mock_settings():
    """Mock HostInfo instance for testing."""
    settings = Mock(spec=HostInfo)
    settings.environment = "local"
    return settings


@pytest.fixture
def process_logging_state() -> Iterator[None]:
    """Restore the process-wide logging state a real configure_logging call changes.

    Covers the root handler and level, the four uvicorn loggers, sys.excepthook,
    warnings capture and structlog's configuration.
    """
    with preserved_logging_state():
        yield
