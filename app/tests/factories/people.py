"""A People stand-in for feature tests: people and their Slack accounts held in memory, reads that can be made to fail."""

import uuid
from datetime import UTC, datetime

from capabilities.audit.api import AuditCaller
from capabilities.people.api import (
    Account,
    Identity,
    IdentityProvider,
    Link,
    LinkTarget,
    People,
    Person,
    PersonStatus,
    Profile,
    Provenance,
)
from contracts.operations import ErrorCode, OperationResult

SLACK_TENANT = "T0SLACK"
CREATED = datetime(2026, 12, 1, tzinfo=UTC)


def person_id(name: str) -> str:
    """A stable person id (a canonical UUID) for a readable test name."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"person:{name}"))


class StubPeople(People):
    """People whose Slack accounts (in ``SLACK_TENANT``) link to a person each.

    ``add(name, *slack_user_ids, active=...)`` creates a person; ``fail_reads`` makes every read a
    transient error, ``failing_accounts`` only ``person_for`` of those Slack user ids and
    ``failing_links`` only ``links`` of those person ids. Writes are not part of what features use,
    so they raise.
    """

    def __init__(self) -> None:
        self._people: dict[str, Person] = {}
        self._accounts: dict[Account, str] = {}
        self.fail_reads = False
        self.failing_accounts: set[str] = set()
        self.failing_links: set[str] = set()
        self.reads = 0

    def add(self, name: str, *slack_user_ids: str, active: bool = True) -> Person:
        """Create the person ``name`` holding the given Slack accounts; their id is ``person_id(name)``."""
        person = Person(
            id=person_id(name),
            status=PersonStatus.ACTIVE if active else PersonStatus.INACTIVE,
            primary_identity=Identity(IdentityProvider.GOOGLE, "example.ca", f"sub-{name}"),
            profile=Profile(display_name=name),
            created_at=CREATED,
            inactive_since=None if active else CREATED,
        )
        self._people[person.id] = person
        for user_id in slack_user_ids:
            self._accounts[Account.slack(SLACK_TENANT, user_id)] = person.id
        return person

    def _failed[T](self) -> OperationResult[T] | None:
        self.reads += 1
        return OperationResult.transient_error("people unavailable", ErrorCode.TIMEOUT) if self.fail_reads else None

    async def get_person(self, person_id: str) -> OperationResult[Person | None]:
        if (failed := self._failed()) is not None:
            return failed
        return OperationResult.success(data=self._people.get(person_id))

    async def person_for(self, target: LinkTarget) -> OperationResult[Person | None]:
        if (failed := self._failed()) is not None:
            return failed
        if isinstance(target, Account) and target.account_id in self.failing_accounts:
            return OperationResult.transient_error("people unavailable", ErrorCode.TIMEOUT)
        holder = self._accounts.get(target) if isinstance(target, Account) else None
        return OperationResult.success(data=self._people.get(holder) if holder else None)

    async def links(self, person_id: str) -> OperationResult[tuple[Link, ...]]:
        if (failed := self._failed()) is not None:
            return failed
        if person_id in self.failing_links:
            return OperationResult.transient_error("people unavailable", ErrorCode.TIMEOUT)
        held = sorted(account.account_id for account, holder in self._accounts.items() if holder == person_id)
        return OperationResult.success(
            data=tuple(Link(Account.slack(SLACK_TENANT, user_id), Provenance.SSO_EMAIL, CREATED) for user_id in held)
        )

    async def create_person(self, caller: AuditCaller, identity: Identity, profile: Profile) -> OperationResult[Person]:
        raise NotImplementedError

    async def link(
        self, caller: AuditCaller, person_id: str, target: LinkTarget, provenance: Provenance
    ) -> OperationResult[Link]:
        raise NotImplementedError

    async def unlink(
        self, caller: AuditCaller, person_id: str, target: LinkTarget, provenance: Provenance
    ) -> OperationResult[None]:
        raise NotImplementedError
