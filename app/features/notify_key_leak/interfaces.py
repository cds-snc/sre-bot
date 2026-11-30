"""The Protocols the response depends on, implemented in ``adapters/``."""

from typing import Protocol

from contracts.operations import OperationResult
from features.notify_key_leak.domain import Announcement, LeakReport, Revocation


class KeyRevoker(Protocol):
    """Asks GC Notify to revoke a reported key."""

    async def revoke(self, report: LeakReport) -> OperationResult[Revocation]:
        """Revoke ``report``'s key once; a failure is classified and never carries the key."""
        ...


class OutcomeAnnouncer(Protocol):
    """Posts an outcome to the conversation the response is announced in."""

    async def announce(self, announcement: Announcement) -> OperationResult[None]:
        """Post ``announcement`` once; a failure is classified, never retried here."""
        ...
