"""Public surface of the queue capability: the operator permission over the work queue.

Features do not import this module to use the queue: they write outbox entries and register
handlers through the queue contract (contracts.queue). This capability holds the operator
control plane, today the dead-letter redrive (decisions/reliability.md).
"""

ADMIN_PERMISSION = "queue.admin"
"""Replay the work queue's dead letters (``POST /api/v1/admin/queue/redrive``)."""
