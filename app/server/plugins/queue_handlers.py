"""Collect every plugin's queue handlers at startup (the register_queue_handlers hook)."""

import pluggy
from structlog.stdlib import BoundLogger

from contracts.queue import QueueHandlerTable
from server.plugins.boot import call_hook_per_plugin


def collect_queue_handlers(pm: pluggy.PluginManager, logger: BoundLogger) -> QueueHandlerTable:
    """Call every plugin's register_queue_handlers; a duplicate type raises and stops startup."""
    table = QueueHandlerTable()
    call_hook_per_plugin(pm, "register_queue_handlers", logger, registry=table)
    return table
