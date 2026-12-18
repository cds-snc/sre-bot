"""Public surface of the people capability: the ``People`` Protocol, its domain types and its provider.

Features and capabilities import this module only (decisions/plugin-architecture.md). A person is
known by an opaque id; identities and accounts link to it with a provenance, each claimed by at
most one person, and every link created or removed is recorded on the audit trail
(decisions/people-and-accounts.md). Reads follow a merged person's tombstone to its survivor.
"""

from typing import Protocol, runtime_checkable

from capabilities.audit.api import AuditCaller
from capabilities.people.domain import (
    Account,
    Identity,
    IdentityProvider,
    Link,
    LinkTarget,
    Person,
    PersonStatus,
    Platform,
    Profile,
    Provenance,
)
from contracts.operations.result import OperationResult
from contracts.security import ActorReference, PersonLink
from contracts.services import ServiceResolver

__all__ = [
    "Account",
    "CallerResolver",
    "Identity",
    "IdentityProvider",
    "Link",
    "LinkTarget",
    "People",
    "Person",
    "PersonStatus",
    "Platform",
    "Profile",
    "Provenance",
    "build_caller_resolver",
    "build_people",
]


@runtime_checkable
class People(Protocol):
    """People, their linked identities and accounts, and who holds a given identity or account.

    A write takes the caller first and records its audit event after it commits, or when it is
    refused (decisions/observability.md, Audit records). Results:

    - ``ALREADY_CLAIMED`` (permanent): another person holds the identity or account; nothing is written;
    - ``NOT_FOUND``: the person does not exist, is a merged tombstone, or does not hold the link to remove;
    - ``PERSON_RECORD_UNREADABLE`` (permanent): a stored person cannot be read, or its tombstones form a
      cycle or a chain longer than ``[people] max_merge_hops``;
    - a transient error from the records store passes through; nothing is written.

    An account without a tenant, or on a platform the app does not know, raises ``ValueError``.
    """

    async def create_person(self, caller: AuditCaller, identity: Identity, profile: Profile) -> OperationResult[Person]:
        """Create an active person from an identity read from its IdP, claiming the identity with an ``idp`` link."""
        ...

    async def link(
        self, caller: AuditCaller, person_id: str, target: LinkTarget, provenance: Provenance
    ) -> OperationResult[Link]:
        """Link an identity or account to the person; linking it again to the same person succeeds and records nothing."""
        ...

    async def unlink(
        self, caller: AuditCaller, person_id: str, target: LinkTarget, provenance: Provenance
    ) -> OperationResult[None]:
        """Remove the person's link, so the identity or account no longer resolves to anyone; the link stays as history."""
        ...

    async def get_person(self, person_id: str) -> OperationResult[Person | None]:
        """The person, or the survivor it was merged into; ``None`` when no such person exists."""
        ...

    async def person_for(self, target: LinkTarget) -> OperationResult[Person | None]:
        """The person holding the identity or account, following merges; ``None`` when no one holds it."""
        ...

    async def links(self, person_id: str) -> OperationResult[tuple[Link, ...]]:
        """The person's current identity and account links, in key order (accounts, then identities), not by link time."""
        ...


def build_people(services: ServiceResolver) -> People:
    """The people store on the resolved records contract, audit trail and the [people] table."""
    from capabilities.people.providers import build_record_people  # noqa: PLC0415 - providers import the store, which imports this module

    return build_record_people(services)


@runtime_checkable
class CallerResolver(Protocol):
    """Resolves an authenticated caller's platform account to a person at the entry point.

    Never refuses and never raises: an account linked to nobody is unlinked, and one whose records
    could not be read is unresolved with the reason (decisions/platform-entrypoints.md).
    """

    async def resolve(self, actor: ActorReference, *, source_address: str | None = None) -> PersonLink:
        """The person behind ``actor``; ``source_address`` is the requester's, for the audit of a link it makes."""
        ...


def build_caller_resolver(services: ServiceResolver) -> CallerResolver:
    """The Backstage caller resolver over the people store and [people] backstage_link_mode; one per process."""
    from capabilities.people.providers import build_backstage_caller_resolver  # noqa: PLC0415 - providers import the store, which imports this module

    return build_backstage_caller_resolver(services)
