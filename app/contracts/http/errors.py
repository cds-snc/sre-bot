"""OperationFailed: how a route answers a failed operation.

A route raises it with the result it cannot serve; the host's one exception handler
renders the result through ``problem_for`` as application/problem+json.
"""

from typing import Any

from contracts.operations import OperationResult


class OperationFailed(Exception):
    """A route's failed operation, carrying the result and an optional caller-facing detail for a 4xx."""

    def __init__(self, result: OperationResult[Any], detail: str | None = None) -> None:
        if result.is_success:
            raise ValueError("a successful result cannot fail a route")
        super().__init__(result.error_code or result.status.value)
        self.result = result
        self.detail = detail
