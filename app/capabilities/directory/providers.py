"""Singleton provider of the directory capability: the Google adapter over the tenant's delegated credentials."""

from functools import cache
from typing import TYPE_CHECKING

from capabilities.directory.adapters.google import GoogleDirectoryProvider, tenant_directory_access
from capabilities.directory.api import DirectoryProvider

if TYPE_CHECKING:
    from collections.abc import Callable

    from googleapiclient._apis.admin.directory_v1 import DirectoryResource as AdminDirectoryResource


def build_google_directory_provider(
    get_service: Callable[[list[str]], AdminDirectoryResource],
    customer_id: str,
) -> DirectoryProvider:
    """Build a GoogleDirectoryProvider with an injected, per-call scoped service factory.

    Args:
        get_service: Factory building a scoped Admin Directory Resource for a
            given OAuth scope list — called once per operation, preserving
            today's per-call least-privilege delegated-credential behaviour.
        customer_id: Google Workspace customer ID used by directory operations.

    Returns:
        DirectoryProvider: GoogleDirectoryProvider instance.
    """
    return GoogleDirectoryProvider(
        get_service=get_service,
        customer_id=customer_id,
    )


@cache
def get_directory_singleton() -> DirectoryProvider:
    """Build the directory once: the Google adapter over the tenant entry, the only one today."""
    customer_id, get_service = tenant_directory_access()
    return build_google_directory_provider(get_service=get_service, customer_id=customer_id)
