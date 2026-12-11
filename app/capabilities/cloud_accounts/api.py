"""Public surface of the cloud accounts capability: its Protocol, domain type and provider function.

Capabilities and features import this module only (decisions/plugin-architecture.md).

The capability answers which active accounts of the organisation sit under a set of account
groups and outside a set of excluded groups. The vocabulary is vendor-neutral: an account group
is an AWS organisational unit today, an Azure management group or a GCP folder in another binding;
the caller's configuration names the groups by id.

The capability is always present: ``get_cloud_accounts()`` always resolves, and when no
organisation directory is configured the source answers ``is_available()`` false and
``CLOUD_ACCOUNTS_UNAVAILABLE`` on every read. The read is synchronous and may take seconds on a
large organisation, so a caller reads it from a background job, never on a request.
"""

from collections.abc import Sequence
from typing import Protocol

from capabilities.cloud_accounts.domain import MemberAccount
from contracts.operations.result import OperationResult

__all__ = ["CloudAccounts", "MemberAccount", "get_cloud_accounts"]


class CloudAccounts(Protocol):
    """The organisation's accounts, read by account group."""

    def is_available(self) -> bool:
        """Return whether an organisation directory backs the reads."""
        ...

    def active_accounts(self, included: Sequence[str], excluded: Sequence[str]) -> OperationResult[frozenset[str]]:
        """Return the ids of the active accounts under each included group and every group beneath it.

        An excluded group removes itself and its whole subtree from the walk. A read past the
        capability's bounds fails with ``CLOUD_ACCOUNTS_LIMIT_EXCEEDED``; a directory error keeps
        its classified status; an unconfigured source answers ``CLOUD_ACCOUNTS_UNAVAILABLE``.

        Args:
            included: Ids of the groups whose subtrees are read.
            excluded: Ids of the groups whose subtrees are skipped; excluded wins.
        """
        ...


def get_cloud_accounts() -> CloudAccounts:
    """Return the process cloud accounts source: the configured directory, or one reporting unavailable."""
    from capabilities.cloud_accounts.providers import get_cloud_accounts_singleton  # noqa: PLC0415 - adapters import this module

    return get_cloud_accounts_singleton()
