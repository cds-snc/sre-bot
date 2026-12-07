"""Structured logging infrastructure.

This package provides centralized logging configuration and utilities
for the SRE Bot application using structlog.

Best Practices (per structlog documentation):
    1. Use structlog.get_logger() to get a logger (standard API)
    2. Use logger.bind(key=value) to add context to a logger
    3. Request-scoped context (request_id) is bound by the host's request_id middleware
       (server/request_id.py) and merged into every line through contextvars
    4. configure_logging() runs once, in the app factory's configuration phase

Public API:
    - configure_logging(environment, logging_settings): Initialize logging for the application

Formatters:
    - mask_sensitive_data(): Processor to redact sensitive fields

Example (Best Practice):
    import structlog
    from infrastructure.logging import configure_logging

    # Once, in the app factory's configuration phase
    configure_logging(identity.environment, get_logging_settings())

    # In a module (standard structlog pattern)
    logger = structlog.get_logger()

    def process_item(item_id: str):
        log = logger.bind(item_id=item_id)
        log.info("processing_item")
"""

# Log formatters/processors
from infrastructure.logging.formatters import (
    SENSITIVE_PATTERNS,
    mask_sensitive_data,
)
from infrastructure.logging.settings import LoggingSettings, get_logging_settings
from infrastructure.logging.setup import (
    configure_logging,
)

__all__ = [
    # Setup
    "configure_logging",
    # Formatters
    "mask_sensitive_data",
    "SENSITIVE_PATTERNS",
    # Settings
    "LoggingSettings",
    "get_logging_settings",
]
