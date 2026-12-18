"""The people store on the records contract: people, their identity and account claims, and their links.

An async port over the sync ``RecordStore``: each records call runs in one ``asyncio.to_thread``
here, never in callers (decisions/outbound-clients.md async ports). Over ``InMemoryRecordStore`` it
is also the in-memory fake consumers' tests use (decisions/cloud-portability.md rule 4).

Each identity or account is held by at most one person: a link writes the claim item (guarded so
it holds no person yet) and the link item in one ``write_atomically``, and an unlink clears the
claim's person under a guard naming the holder and marks the link removed, so a removed link stays
as history and a later link takes the cleared claim over (decisions/people-and-accounts.md,
Records). Every write's audit event follows its commit or its refusal.
"""

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

import structlog

from capabilities.audit.api import AuditCaller, AuditEvent, AuditOutcome, AuditTarget, AuditTrail
from capabilities.people.api import (
    Account,
    Identity,
    IdentityProvider,
    Link,
    LinkTarget,
    People,
    Person,
    PersonStatus,
    Platform,
    Profile,
    Provenance,
)
from capabilities.people.domain import (
    AccountState,
    EmailKey,
    EmailKeyer,
    FlagReason,
    IdentityState,
    LinkEvidence,
    SlackMembership,
    is_person_id,
    new_person_id,
)
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.records import (
    AtomicWriteResult,
    Expected,
    KeySchema,
    MustNotExist,
    PutRecord,
    RecordIndex,
    RecordQuery,
    RecordStore,
    RecordTable,
    RecordWrite,
    RemoveAttribute,
    SetAttribute,
    UpdateRecord,
)

# Keys of the people table: every item's ``pk`` and ``sk``, built from opaque ids only.
#
# A person's item, links and (later) homes share the partition ``person#<id>``; each identity is
# claimed under ``identity#<idp>#<tenant>`` and each account under ``account#<platform>#<tenant>``, with
# the subject or account id as the sort key. A part is percent-encoded for ``%`` and ``#``, so a
# delimiter inside a tenant or subject cannot make two targets share a key, and an encoded key past
# the table's byte limits is refused before any write.
PARTITION = "pk"
SORT = "sk"
PERSON_SORT = "person"
IDENTITY_PREFIX = "identity"
ACCOUNT_PREFIX = "account"
SEPARATOR = "#"

# DynamoDB's key size limits in UTF-8 bytes, the lowest the records contract's stores share.
MAX_PARTITION_BYTES = 2048
MAX_SORT_BYTES = 1024


def _part(value: str) -> str:
    if not value:
        raise ValueError("a key part is never empty")
    return value.replace("%", "%25").replace(SEPARATOR, "%23")


def _join(*parts: str) -> str:
    return SEPARATOR.join(parts)


def _checked(partition: str, sort: str) -> dict[str, str]:
    if len(partition.encode()) > MAX_PARTITION_BYTES:
        raise ValueError(f"a people partition key holds at most {MAX_PARTITION_BYTES} bytes")
    if len(sort.encode()) > MAX_SORT_BYTES:
        raise ValueError(f"a people sort key holds at most {MAX_SORT_BYTES} bytes")
    return {PARTITION: partition, SORT: sort}


def person_partition(person_id: str) -> str:
    """The partition holding a person's item and links."""
    return _join("person", _part(person_id))


def person_key(person_id: str) -> dict[str, str]:
    """The key of a person's own item."""
    return _checked(person_partition(person_id), PERSON_SORT)


def _parts(target: LinkTarget) -> tuple[str, str, str, str]:
    """The target's prefix, provider or platform, tenant and id, unencoded."""
    if isinstance(target, Identity):
        return IDENTITY_PREFIX, target.idp.value, target.tenant, target.subject
    if target.tenant is None:
        raise ValueError("an account needs its tenant to be claimed or linked")
    return ACCOUNT_PREFIX, Platform(target.platform).value, target.tenant, target.account_id


def link_sort(target: LinkTarget) -> str:
    """The sort key of a person's link to ``target``, under the person's partition."""
    prefix, source, tenant, value = _parts(target)
    sort = _join(prefix, source, _part(tenant), _part(value))
    _checked("", sort)
    return sort


def link_key(person_id: str, target: LinkTarget) -> dict[str, str]:
    """The key of a person's link to ``target``."""
    return _checked(person_partition(person_id), link_sort(target))


def claim_key(target: LinkTarget) -> dict[str, str]:
    """The key of the item that says which person, if any, holds ``target``."""
    prefix, source, tenant, value = _parts(target)
    return _checked(_join(prefix, source, _part(tenant)), _part(value))


def parse_link_sort(sort: str) -> LinkTarget | None:
    """The target a link sort key names; ``None`` for any other item or an unknown provider or platform."""
    parts = sort.split(SEPARATOR)
    if len(parts) != 4 or not all(parts):
        return None
    prefix, source, tenant, value = parts
    if prefix == IDENTITY_PREFIX and source in IdentityProvider:
        return Identity(IdentityProvider(source), unquote(tenant), unquote(value))
    if prefix == ACCOUNT_PREFIX and source in Platform:
        return Account(source, unquote(tenant), unquote(value))
    return None


PERSON_ID = "person_id"
MERGED_INTO = "merged_into"
REMOVED_AT = "removed_at"
STATUS = "status"
INACTIVE_SINCE = "inactive_since"
MANAGER_ID = "manager_id"
# On an identity claim: whether its IdP still has it active (absent counts as active), since when it is
# not, and the fingerprint of the profile an import last read from it.
IDP_ACTIVE = "idp_active"
IDP_INACTIVE_SINCE = "idp_inactive_since"
PROFILE_FINGERPRINT = "profile_fingerprint"
# On an identity claim: the keyed hash of the identity's email (EmailKey), which an sso_email match reads.
EMAIL_KEY = "email_key"
# On an account claim: the platform's attributes as an import last read them, whether the platform
# still has the account active (absent counts as active) and since when not, and, once linked by
# sso_email, the link's provenance, its evidence and any open flag (mirrored on the link).
PLATFORM_ACTIVE = "platform_active"
PLATFORM_INACTIVE_SINCE = "platform_inactive_since"
MEMBERSHIP = "membership"
LINK_PROVENANCE = "provenance"
EVIDENCE_ACCOUNT_KEY = "evidence_account_key"
EVIDENCE_IDENTITY_KEY = "evidence_identity_key"
FLAG_REASON = "flag_reason"
FLAGGED_AT = "flagged_at"
# One item per flagged link, so SRE lists flags with one query: pk FLAG_PARTITION, sk the link's sort key.
FLAG_PARTITION = "flag#link"
SEEN_AT = "seen_at"
PROFILE_ATTRIBUTES = ("display_name", "email", MANAGER_ID)
LINK_TARGET = "person_link"
PERSON_TARGET = "person"

PERSON_RECORD_UNREADABLE = "people_person_record_unreadable"
LINK_RECORD_UNREADABLE = "people_link_record_unreadable"

logger = structlog.get_logger(__name__)


BY_EMAIL_KEY = "by_email_key"


def people_table(name: str) -> RecordTable:
    """The people table: ``pk`` and ``sk`` strings, the keys-only ``by_email_key`` index and no expiry (terraform/dynamodb.tf).

    Only identity claims carry ``email_key``, so the index is sparse; it copies keys only, since the
    key is personal data, and a match is read again by its table key.
    """
    return RecordTable(
        name=name,
        key=KeySchema(partition=PARTITION, sort=SORT),
        indexes={BY_EMAIL_KEY: RecordIndex(physical_name=BY_EMAIL_KEY, key=KeySchema(partition=EMAIL_KEY), keys_only=True)},
    )


def _now() -> datetime:
    return datetime.now(UTC)


def _audit_code(code: str | None) -> ErrorCode:
    return ErrorCode(code) if code is not None and code in ErrorCode.__members__.values() else ErrorCode.UNEXPECTED_ERROR


def _unreadable[T](message: str) -> OperationResult[T]:
    return OperationResult.permanent_error(message=message, error_code=ErrorCode.PERSON_RECORD_UNREADABLE)


def _not_found[T](message: str) -> OperationResult[T]:
    return OperationResult.error(OperationStatus.NOT_FOUND, message, error_code=ErrorCode.NOT_FOUND)


def _claimed[T]() -> OperationResult[T]:
    return OperationResult.permanent_error(
        message="another person holds this identity or account", error_code=ErrorCode.ALREADY_CLAIMED
    )


def _relay[T](result: OperationResult[Any]) -> OperationResult[T]:
    return OperationResult.error(result.status, result.message or "the people store failed", result.error_code)


def _person_from(item: dict[str, Any]) -> Person:
    """The person an item holds; raises ``ValueError`` or ``KeyError`` when it cannot be read."""
    return Person(
        id=item[PERSON_ID],
        status=PersonStatus(item["status"]),
        primary_identity=Identity(IdentityProvider(item["primary_idp"]), item["primary_tenant"], item["primary_subject"]),
        profile=Profile(display_name=item.get("display_name"), email=item.get("email"), manager_id=item.get(MANAGER_ID)),
        created_at=datetime.fromisoformat(item["created_at"]),
        merged_into=item.get(MERGED_INTO),
        inactive_since=datetime.fromisoformat(item[INACTIVE_SINCE]) if item.get(INACTIVE_SINCE) else None,
    )


def _profile_values(profile: Profile) -> dict[str, str]:
    """The profile's stored attributes; an empty one is left out."""
    return {
        name: value
        for name, value in zip(PROFILE_ATTRIBUTES, (profile.display_name, profile.email, profile.manager_id), strict=True)
        if value
    }


def _state_from(idp: IdentityProvider, tenant: str, item: dict[str, Any]) -> IdentityState:
    """The identity state a claim item holds; raises ``ValueError`` on an empty subject."""
    holder = item.get(PERSON_ID)
    fingerprint = item.get(PROFILE_FINGERPRINT)
    email_key = item.get(EMAIL_KEY)
    return IdentityState(
        identity=Identity(idp, tenant, unquote(str(item.get(SORT, "")))),
        person_id=holder if isinstance(holder, str) else None,
        active=item.get(IDP_ACTIVE) is not False,
        fingerprint=fingerprint if isinstance(fingerprint, str) else None,
        email_key=email_key if isinstance(email_key, str) else None,
    )


def _text(item: dict[str, Any], name: str) -> str | None:
    value = item.get(name)
    return value if isinstance(value, str) and value else None


def _account_state_from(platform: Platform, tenant: str, item: dict[str, Any]) -> AccountState:
    """The account state a claim item holds; raises ``ValueError`` on an empty account id."""
    account_id = unquote(str(item.get(SORT, "")))
    if not account_id:
        raise ValueError("an account claim names its account")
    membership, provenance, flag = _text(item, MEMBERSHIP), _text(item, LINK_PROVENANCE), _text(item, FLAG_REASON)
    account_key, identity_key = _text(item, EVIDENCE_ACCOUNT_KEY), _text(item, EVIDENCE_IDENTITY_KEY)
    return AccountState(
        account=Account(platform.value, tenant, account_id),
        person_id=_text(item, PERSON_ID),
        active=item.get(PLATFORM_ACTIVE) is not False,
        display_name=_text(item, "display_name"),
        email=_text(item, "email"),
        membership=SlackMembership(membership) if membership is not None and membership in SlackMembership else None,
        provenance=Provenance(provenance) if provenance is not None and provenance in Provenance else None,
        evidence=LinkEvidence(account_key, identity_key) if account_key and identity_key else None,
        flag_reason=FlagReason(flag) if flag is not None and flag in FlagReason else None,
        seen_at=_text(item, SEEN_AT),
    )


def _optional(name: str, value: str | None) -> SetAttribute | RemoveAttribute:
    return SetAttribute(name, value) if value else RemoveAttribute(name)


class RecordPeople(People):
    """People on the records contract, with each link change recorded on the audit trail."""

    def __init__(
        self,
        records: RecordStore,
        table: RecordTable,
        audit: AuditTrail,
        *,
        max_merge_hops: int,
        keyer: EmailKeyer | None,
        clock: Callable[[], datetime] = _now,
        new_id: Callable[[], str] = new_person_id,
    ) -> None:
        self._records = records
        self._table = table
        self._audit = audit
        self._max_merge_hops = max_merge_hops
        self._keyer = keyer
        self._clock = clock
        self._new_id = new_id

    @property
    def keyer(self) -> EmailKeyer | None:
        """The email keyer, ``None`` while [people] email_key_secret is unset: no email key is then written or matched."""
        return self._keyer

    def email_key(self, email: str | None) -> EmailKey | None:
        """The key of ``email`` under the configured secret; ``None`` without a keyer or for an address with no key."""
        return self._keyer.of(email) if self._keyer is not None else None

    def _key_value(self, email: str | None) -> str | None:
        key = self.email_key(email)
        return key.value if key else None

    async def create_person(
        self, caller: AuditCaller, identity: Identity, profile: Profile, *, fingerprint: str | None = None
    ) -> OperationResult[Person]:
        """Write the person, the identity's claim and its ``idp`` link in one atomic step.

        An import passes the fingerprint of the profile it read, kept on the claim so its next run
        can tell the profile unchanged without reading the person.
        """
        now = self._clock()
        person = Person(id=self._new_id(), status=PersonStatus.ACTIVE, primary_identity=identity, profile=profile, created_at=now)
        item: dict[str, Any] = {
            **person_key(person.id),
            PERSON_ID: person.id,
            STATUS: person.status.value,
            "primary_idp": identity.idp.value,
            "primary_tenant": identity.tenant,
            "primary_subject": identity.subject,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        item |= _profile_values(profile)
        writes = [
            PutRecord(self._table, item, MustNotExist()),
            *self._link_writes(
                person.id, identity, Provenance.IDP, now, fingerprint=fingerprint, email_key=self.email_key(profile.email)
            ),
        ]
        claim_target = AuditTarget(kind="identity", id=link_sort(identity))
        written = await self._write(writes)
        if not written.is_success:
            await self._record(caller, "people.person.create", claim_target, AuditOutcome.FAILED, _audit_code(written.error_code))
            return _relay(written)
        if written.data is not None and not written.data.committed:
            await self._record(caller, "people.person.create", claim_target, AuditOutcome.REFUSED, ErrorCode.ALREADY_CLAIMED)
            return _claimed()
        await self._record(caller, "people.person.create", AuditTarget(kind=PERSON_TARGET, id=person.id), AuditOutcome.APPLIED)
        await self._record(caller, "people.link.create", self._link_target(person.id, identity), AuditOutcome.APPLIED)
        return OperationResult.success(data=person)

    async def link(
        self, caller: AuditCaller, person_id: str, target: LinkTarget, provenance: Provenance
    ) -> OperationResult[Link]:
        """Claim the target for the person and write the link, guarded on a live person and a free claim."""
        provenance = Provenance(provenance)
        now = self._clock()
        audit_target = self._link_target(person_id, target)
        if not is_person_id(person_id):
            await self._record(caller, "people.link.create", audit_target, AuditOutcome.REFUSED, ErrorCode.NOT_FOUND)
            return _not_found("no such person")
        live_person = UpdateRecord(
            self._table, person_key(person_id), [SetAttribute("updated_at", now.isoformat())], expected={MERGED_INTO: None}
        )
        exists = False
        if isinstance(target, Account):
            read = await asyncio.to_thread(self._records.get, self._table, claim_key(target))
            if not read.is_success and read.status is not OperationStatus.NOT_FOUND:
                return _relay(read)
            exists = read.is_success and read.data is not None
        written = await self._write([live_person, *self._link_writes(person_id, target, provenance, now, claim_exists=exists)])
        if not written.is_success:
            await self._record(caller, "people.link.create", audit_target, AuditOutcome.FAILED, _audit_code(written.error_code))
            return _relay(written)
        conflict = written.data.conflict if written.data is not None else None
        if conflict is None:
            await self._record(caller, "people.link.create", audit_target, AuditOutcome.APPLIED)
            return OperationResult.success(data=Link(target=target, provenance=provenance, linked_at=now))
        if conflict.index == 0:
            await self._record(caller, "people.link.create", audit_target, AuditOutcome.REFUSED, ErrorCode.NOT_FOUND)
            return _not_found("no such person, or the person was merged into another")
        held = await self._existing_link(person_id, target)
        if held is not None:
            return OperationResult.success(data=held)
        await self._record(caller, "people.link.create", audit_target, AuditOutcome.REFUSED, ErrorCode.ALREADY_CLAIMED)
        return _claimed()

    async def unlink(
        self, caller: AuditCaller, person_id: str, target: LinkTarget, provenance: Provenance
    ) -> OperationResult[None]:
        """Clear the claim under a guard naming the person and mark the link removed, in one atomic step."""
        provenance = Provenance(provenance)
        now = self._clock().isoformat()
        audit_target = self._link_target(person_id, target)
        if not is_person_id(person_id):
            await self._record(caller, "people.link.remove", audit_target, AuditOutcome.REFUSED, ErrorCode.NOT_FOUND)
            return _not_found("the person holds no such link")
        writes: list[RecordWrite] = [
            UpdateRecord(
                self._table,
                claim_key(target),
                [RemoveAttribute(PERSON_ID), SetAttribute("released_at", now)],
                expected={PERSON_ID: person_id},
            ),
            UpdateRecord(
                self._table,
                link_key(person_id, target),
                [SetAttribute(REMOVED_AT, now), SetAttribute("removed_provenance", provenance.value)],
                expected={REMOVED_AT: None},
            ),
        ]
        written = await self._write(writes)
        if not written.is_success:
            await self._record(caller, "people.link.remove", audit_target, AuditOutcome.FAILED, _audit_code(written.error_code))
            return _relay(written)
        if written.data is not None and not written.data.committed:
            await self._record(caller, "people.link.remove", audit_target, AuditOutcome.REFUSED, ErrorCode.NOT_FOUND)
            return _not_found("the person holds no such link")
        await self._record(caller, "people.link.remove", audit_target, AuditOutcome.APPLIED)
        return OperationResult.success()

    async def get_person(self, person_id: str) -> OperationResult[Person | None]:
        """Read the person and follow ``merged_into`` to the survivor, at most ``max_merge_hops`` times."""
        if not is_person_id(person_id):
            return OperationResult.success(data=None)
        seen = {person_id}
        current = person_id
        for _ in range(self._max_merge_hops + 1):
            read = await asyncio.to_thread(self._records.get, self._table, person_key(current))
            if read.status is OperationStatus.NOT_FOUND:
                if current == person_id:
                    return OperationResult.success(data=None)
                logger.error(PERSON_RECORD_UNREADABLE, person_id=person_id, missing_survivor=current)
                return _unreadable("a merged person's survivor does not exist")
            if not read.is_success:
                return _relay(read)
            try:
                person = _person_from(read.data or {})
            except KeyError, TypeError, ValueError:
                logger.error(PERSON_RECORD_UNREADABLE, person_id=current)
                return _unreadable("a stored person cannot be read")
            if person.merged_into is None:
                return OperationResult.success(data=person)
            if person.merged_into in seen:
                logger.error(PERSON_RECORD_UNREADABLE, person_id=person_id, merge_cycle_at=person.merged_into)
                return _unreadable("a merged person's tombstones form a cycle")
            seen.add(person.merged_into)
            current = person.merged_into
        logger.error(PERSON_RECORD_UNREADABLE, person_id=person_id, max_merge_hops=self._max_merge_hops)
        return _unreadable("a merged person's tombstones are longer than [people] max_merge_hops")

    async def person_for(self, target: LinkTarget) -> OperationResult[Person | None]:
        """Read the target's claim, then the person holding it."""
        holder = await self._holder(target)
        if not holder.is_success:
            return _relay(holder)
        if holder.data is None:
            return OperationResult.success(data=None)
        return await self.get_person(holder.data)

    async def links(self, person_id: str) -> OperationResult[tuple[Link, ...]]:
        """Query the person's partition and keep its current identity and account links."""
        if not is_person_id(person_id):
            return OperationResult.success(data=())
        read = await asyncio.to_thread(self._records.query, self._table, RecordQuery(partition=person_partition(person_id)))
        if not read.is_success:
            return _relay(read)
        found: list[Link] = []
        for item in read.data or []:
            if REMOVED_AT in item:
                continue
            link = self._link_from(item)
            if link is not None:
                found.append(link)
        return OperationResult.success(data=tuple(found))

    async def identities_in(
        self, idp: IdentityProvider, tenant: str, *, max_items: int
    ) -> OperationResult[tuple[IdentityState, ...]]:
        """Every identity claimed in the IdP tenant, with its holder, IdP state and profile fingerprint.

        One query on the tenant's claim partition, strongly consistent; more than ``max_items``
        claims fail with ``PEOPLE_IDENTITIES_LIMIT_EXCEEDED`` rather than a truncated list.
        """
        idp = IdentityProvider(idp)
        partition = _join(IDENTITY_PREFIX, idp.value, _part(tenant))
        read = await asyncio.to_thread(self._records.query, self._table, RecordQuery(partition=partition, limit=max_items + 1))
        if not read.is_success:
            return _relay(read)
        items = list(read.data or [])
        if len(items) > max_items:
            return OperationResult.permanent_error(
                message=f"the tenant holds more than {max_items} identities",
                error_code=ErrorCode.PEOPLE_IDENTITIES_LIMIT_EXCEEDED,
            )
        states: list[IdentityState] = []
        for item in items:
            try:
                states.append(_state_from(idp, tenant, item))
            except ValueError:
                logger.warning(LINK_RECORD_UNREADABLE, partition=item.get(PARTITION), sort=item.get(SORT))
        return OperationResult.success(data=tuple(states))

    async def set_identity_active(
        self, caller: AuditCaller, identity: Identity, *, active: bool, reason: str
    ) -> OperationResult[PersonStatus]:
        """Record whether the IdP still has the identity active, and the person's status that follows.

        The person goes inactive when no identity linked to it stays active, and active again when
        one returns; the claim and the person change in one atomic write, guarded on the holder, the
        person's status and, when the status is decided from them, the person's other identity claims
        as read, so a concurrent change to any of them is a ``WRITE_CONFLICT`` the caller retries and
        writes nothing. A status change is audited with ``reason`` (never personal data).
        Returns the person's status; ``NOT_FOUND`` when no person holds the identity.
        """
        holder = await self._holder(identity)
        if not holder.is_success:
            return _relay(holder)
        if holder.data is None:
            return _not_found("no person holds this identity")
        found = await self.get_person(holder.data)
        if not found.is_success:
            return _relay(found)
        if found.data is None:
            return _not_found("no person holds this identity")
        person = found.data
        now = self._clock()
        claim_changes: list[SetAttribute | RemoveAttribute] = (
            [SetAttribute(IDP_ACTIVE, True), RemoveAttribute(IDP_INACTIVE_SINCE)]
            if active
            else [SetAttribute(IDP_ACTIVE, False), SetAttribute(IDP_INACTIVE_SINCE, now.isoformat())]
        )
        writes: list[RecordWrite] = [
            UpdateRecord(self._table, claim_key(identity), claim_changes, expected={PERSON_ID: holder.data})
        ]
        status = person.status
        changes: list[Any] = []
        if active and person.status is PersonStatus.INACTIVE:
            status = PersonStatus.ACTIVE
            changes = [SetAttribute(STATUS, status.value), RemoveAttribute(INACTIVE_SINCE)]
        elif not active and person.status is PersonStatus.ACTIVE:
            others = await self._other_identities(person.id, identity, now)
            if not others.is_success or others.data is None:
                return _relay(others)
            any_active, guards = others.data
            writes.extend(guards)
            if not any_active:
                status = PersonStatus.INACTIVE
                changes = [SetAttribute(STATUS, status.value), SetAttribute(INACTIVE_SINCE, now.isoformat())]
        if status is not person.status:
            changes.append(SetAttribute("updated_at", now.isoformat()))
            writes.append(
                UpdateRecord(
                    self._table,
                    person_key(person.id),
                    changes,
                    expected={MERGED_INTO: None, STATUS: person.status.value},
                )
            )
        action = "people.person.reactivate" if active else "people.person.deactivate"
        target = AuditTarget(kind=PERSON_TARGET, id=person.id)
        written = await self._write(writes)
        if not written.is_success or (written.data is not None and not written.data.committed):
            if status is not person.status:
                code = _audit_code(written.error_code) if not written.is_success else ErrorCode.WRITE_CONFLICT
                await self._record(caller, action, target, AuditOutcome.FAILED, code, reason=reason)
            if not written.is_success:
                return _relay(written)
            return OperationResult.transient_error(
                message="the identity or its person changed during the write", error_code=ErrorCode.WRITE_CONFLICT
            )
        if status is not person.status:
            await self._record(caller, action, target, AuditOutcome.APPLIED, reason=reason)
        return OperationResult.success(data=status)

    async def refresh_profile(
        self, caller: AuditCaller, identity: Identity, profile: Profile, *, fingerprint: str, known: IdentityState | None = None
    ) -> OperationResult[bool]:
        """Keep the fingerprint on the claim and, from the person's primary identity, write a changed profile.

        Returns whether the profile changed; the change is audited with the changed attributes'
        names, never their values. ``NOT_FOUND`` when no person holds the identity. With ``known``,
        the claim as the import read it, the write is guarded on its fingerprint and email key, so
        a write from a stale read answers ``WRITE_CONFLICT`` and changes nothing.
        """
        holder = await self._holder(identity)
        if not holder.is_success:
            return _relay(holder)
        if holder.data is None:
            return _not_found("no person holds this identity")
        found = await self.get_person(holder.data)
        if not found.is_success:
            return _relay(found)
        if found.data is None:
            return _not_found("no person holds this identity")
        person = found.data
        now = self._clock()
        writes: list[RecordWrite] = [
            UpdateRecord(
                self._table,
                claim_key(identity),
                [SetAttribute(PROFILE_FINGERPRINT, fingerprint), _optional(EMAIL_KEY, self._key_value(profile.email))],
                expected={PERSON_ID: holder.data}
                | ({PROFILE_FINGERPRINT: known.fingerprint, EMAIL_KEY: known.email_key} if known is not None else {}),
            )
        ]
        stored, wanted = _profile_values(person.profile), _profile_values(profile)
        changed = [name for name in PROFILE_ATTRIBUTES if stored.get(name) != wanted.get(name)]
        if person.primary_identity != identity:
            changed = []
        if changed:
            changes: list[Any] = [
                SetAttribute(name, wanted[name]) if name in wanted else RemoveAttribute(name) for name in changed
            ]
            changes.append(SetAttribute("updated_at", now.isoformat()))
            writes.append(UpdateRecord(self._table, person_key(person.id), changes, expected={MERGED_INTO: None}))
        target = AuditTarget(kind=PERSON_TARGET, id=person.id)
        reason = f"changed: {', '.join(changed)}"
        written = await self._write(writes)
        if not written.is_success or (written.data is not None and not written.data.committed):
            if changed:
                code = _audit_code(written.error_code) if not written.is_success else ErrorCode.WRITE_CONFLICT
                await self._record(caller, "people.person.update", target, AuditOutcome.FAILED, code, reason=reason)
            if not written.is_success:
                return _relay(written)
            return OperationResult.transient_error(
                message="the identity or its person changed during the write", error_code=ErrorCode.WRITE_CONFLICT
            )
        if changed:
            await self._record(caller, "people.person.update", target, AuditOutcome.APPLIED, reason=reason)
        return OperationResult.success(data=bool(changed))

    async def accounts_in(self, platform: Platform, tenant: str, *, max_items: int) -> OperationResult[tuple[AccountState, ...]]:
        """Every account claimed in the platform tenant, linked or not, with its attributes and link basis.

        One query on the tenant's claim partition, strongly consistent; more than ``max_items``
        claims fail with ``PEOPLE_ACCOUNTS_LIMIT_EXCEEDED`` rather than a truncated list.
        """
        platform = Platform(platform)
        partition = _join(ACCOUNT_PREFIX, platform.value, _part(tenant))
        read = await asyncio.to_thread(self._records.query, self._table, RecordQuery(partition=partition, limit=max_items + 1))
        if not read.is_success:
            return _relay(read)
        items = list(read.data or [])
        if len(items) > max_items:
            return OperationResult.permanent_error(
                message=f"the tenant holds more than {max_items} accounts", error_code=ErrorCode.PEOPLE_ACCOUNTS_LIMIT_EXCEEDED
            )
        states: list[AccountState] = []
        for item in items:
            try:
                states.append(_account_state_from(platform, tenant, item))
            except ValueError:
                logger.warning(LINK_RECORD_UNREADABLE, partition=item.get(PARTITION), sort=item.get(SORT))
        return OperationResult.success(data=tuple(states))

    async def save_account(
        self,
        account: Account,
        *,
        display_name: str | None,
        email: str | None,
        membership: SlackMembership,
        active: bool,
        known: AccountState | None,
    ) -> OperationResult[None]:
        """Write an account's claim with the attributes the platform listed, never touching who holds it.

        ``known`` is the claim as read: absent, a new unlinked claim is created; present, its
        attributes and platform state are updated, with the day it turned inactive, guarded on the
        claim's ``seen_at`` as read, so a write from a stale read answers ``WRITE_CONFLICT``. Not audited: the
        claim mirrors the platform's directory, and the import reports counts (decisions/observability.md).
        """
        now = self._clock().isoformat()
        if known is None:
            item: dict[str, Any] = {**claim_key(account), MEMBERSHIP: membership.value, PLATFORM_ACTIVE: active, SEEN_AT: now}
            item |= {name: value for name, value in (("display_name", display_name), ("email", email)) if value}
            if not active:
                item[PLATFORM_INACTIVE_SINCE] = now
            written = await self._write([PutRecord(self._table, item, MustNotExist())])
        else:
            changes: list[SetAttribute | RemoveAttribute] = [
                _optional("display_name", display_name),
                _optional("email", email),
                SetAttribute(MEMBERSHIP, membership.value),
                SetAttribute(PLATFORM_ACTIVE, active),
                SetAttribute(SEEN_AT, now),
            ]
            if active:
                changes.append(RemoveAttribute(PLATFORM_INACTIVE_SINCE))
            elif known.active:
                changes.append(SetAttribute(PLATFORM_INACTIVE_SINCE, now))
            guard = {SEEN_AT: known.seen_at}
            written = await self._write([UpdateRecord(self._table, claim_key(account), changes, expected=guard)])
        if not written.is_success:
            return _relay(written)
        if written.data is not None and not written.data.committed:
            return OperationResult.transient_error(
                message="the account claim changed during the write", error_code=ErrorCode.WRITE_CONFLICT
            )
        return OperationResult.success()

    async def identities_with_email_key(
        self, key: EmailKey, idp: IdentityProvider, tenant: str
    ) -> OperationResult[tuple[IdentityState, ...]]:
        """The identities of the IdP tenant whose claim holds ``key``, each re-read by its table key.

        The ``by_email_key`` index holds keys only and may lag, so every match is read again,
        strongly consistent, and kept only while its claim still holds the key; a miss proves nothing.
        Identities of another IdP or tenant sharing the key are left out.
        """
        idp = IdentityProvider(idp)
        partition = _join(IDENTITY_PREFIX, idp.value, _part(tenant))
        read = await asyncio.to_thread(self._records.query, self._table, RecordQuery(partition=key.value, index=BY_EMAIL_KEY))
        if not read.is_success:
            return _relay(read)
        states: list[IdentityState] = []
        for hit in read.data or []:
            if hit.get(PARTITION) != partition:
                continue
            item = await asyncio.to_thread(self._records.get, self._table, {PARTITION: partition, SORT: hit.get(SORT)})
            if item.status is OperationStatus.NOT_FOUND:
                continue
            if not item.is_success:
                return _relay(item)
            try:
                state = _state_from(idp, tenant, item.data or {})
            except ValueError:
                logger.warning(LINK_RECORD_UNREADABLE, partition=partition, sort=hit.get(SORT))
                continue
            if state.email_key == key.value:
                states.append(state)
        return OperationResult.success(data=tuple(states))

    async def account_claim(self, account: Account) -> OperationResult[AccountState | None]:
        """The account's claim, strongly consistent; ``None`` when no claim exists."""
        read = await asyncio.to_thread(self._records.get, self._table, claim_key(account))
        if read.status is OperationStatus.NOT_FOUND:
            return OperationResult.success(data=None)
        if not read.is_success:
            return _relay(read)
        if account.tenant is None:
            raise ValueError("an account needs its tenant to be claimed or linked")
        return OperationResult.success(data=_account_state_from(Platform(account.platform), account.tenant, read.data or {}))

    async def create_account_claim(self, account: Account) -> OperationResult[bool]:
        """Create an unlinked claim for an account the platform names on its own requests; ``False`` when one exists.

        The claim holds the account's key, its last-seen time and nothing else: no email, name or
        membership, which the platform's token carries and the link's evidence keys replace. Not
        audited: a claim names no one until it is linked.
        """
        item = {**claim_key(account), PLATFORM_ACTIVE: True, SEEN_AT: self._clock().isoformat()}
        written = await self._write([PutRecord(self._table, item, MustNotExist())])
        if not written.is_success:
            return _relay(written)
        return OperationResult.success(data=written.data is None or written.data.committed)

    async def mark_account_seen(self, account: Account, seen_at: str) -> OperationResult[None]:
        """Set the claim's last-seen time, which retention reads; the claim must exist."""
        written = await self._write([UpdateRecord(self._table, claim_key(account), [SetAttribute(SEEN_AT, seen_at)])])
        if not written.is_success:
            return _relay(written)
        return OperationResult.success()

    async def link_sso_email(
        self, caller: AuditCaller, person_id: str, account: Account, evidence: LinkEvidence
    ) -> OperationResult[Link]:
        """Link an imported account to the person by sso_email, recording its evidence on the claim and the link.

        One atomic write guarded on a live person and an unheld claim; audited as ``people.link.create``.
        ``ALREADY_CLAIMED`` when another person holds the account, ``NOT_FOUND`` when the person is gone.
        """
        now = self._clock()
        audit_target = self._link_target(person_id, account)
        basis = {
            LINK_PROVENANCE: Provenance.SSO_EMAIL.value,
            EVIDENCE_ACCOUNT_KEY: evidence.account_key,
            EVIDENCE_IDENTITY_KEY: evidence.identity_key,
        }
        writes: list[RecordWrite] = [
            UpdateRecord(
                self._table, person_key(person_id), [SetAttribute("updated_at", now.isoformat())], expected={MERGED_INTO: None}
            ),
            UpdateRecord(
                self._table,
                claim_key(account),
                [SetAttribute(PERSON_ID, person_id), SetAttribute("claimed_at", now.isoformat())]
                + [SetAttribute(name, value) for name, value in basis.items()],
                expected={PERSON_ID: None},
            ),
            PutRecord(
                self._table,
                {**link_key(person_id, account), "provenance": Provenance.SSO_EMAIL.value, "linked_at": now.isoformat()}
                | {name: value for name, value in basis.items() if name != LINK_PROVENANCE},
            ),
        ]
        written = await self._write(writes)
        if not written.is_success:
            await self._record(caller, "people.link.create", audit_target, AuditOutcome.FAILED, _audit_code(written.error_code))
            return _relay(written)
        conflict = written.data.conflict if written.data is not None else None
        if conflict is None:
            await self._record(
                caller, "people.link.create", audit_target, AuditOutcome.APPLIED, reason=Provenance.SSO_EMAIL.value
            )
            return OperationResult.success(data=Link(target=account, provenance=Provenance.SSO_EMAIL, linked_at=now))
        if conflict.index == 0:
            await self._record(caller, "people.link.create", audit_target, AuditOutcome.REFUSED, ErrorCode.NOT_FOUND)
            return _not_found("no such person, or the person was merged into another")
        await self._record(caller, "people.link.create", audit_target, AuditOutcome.REFUSED, ErrorCode.ALREADY_CLAIMED)
        return _claimed()

    async def flag_link(self, caller: AuditCaller, person_id: str, account: Account, reason: FlagReason) -> OperationResult[None]:
        """Flag the person's link to the account for SRE: on the claim, the link and the flag list, in one write.

        Guarded on the holder; the link still resolves. Audited as ``people.link.flag`` with the reason.
        """
        return await self._set_flag(caller, person_id, account, FlagReason(reason))

    async def unflag_link(self, caller: AuditCaller, person_id: str, account: Account) -> OperationResult[None]:
        """Clear the link's flag once its evidence agrees again, in one write; audited as ``people.link.unflag``."""
        return await self._set_flag(caller, person_id, account, None)

    async def _set_flag(
        self, caller: AuditCaller, person_id: str, account: Account, reason: FlagReason | None
    ) -> OperationResult[None]:
        now = self._clock().isoformat()
        action = "people.link.flag" if reason is not None else "people.link.unflag"
        audit_target = self._link_target(person_id, account)
        flag: list[SetAttribute | RemoveAttribute] = (
            [SetAttribute(FLAG_REASON, reason.value), SetAttribute(FLAGGED_AT, now)]
            if reason is not None
            else [RemoveAttribute(FLAG_REASON), RemoveAttribute(FLAGGED_AT)]
        )
        listed: dict[str, Any] = {PARTITION: FLAG_PARTITION, SORT: link_sort(account), PERSON_ID: person_id}
        listed |= {FLAG_REASON: reason.value, FLAGGED_AT: now} if reason is not None else {"cleared_at": now}
        writes: list[RecordWrite] = [
            UpdateRecord(self._table, claim_key(account), flag, expected={PERSON_ID: person_id}),
            UpdateRecord(self._table, link_key(person_id, account), flag, expected={REMOVED_AT: None}),
            PutRecord(self._table, listed),
        ]
        written = await self._write(writes)
        reason_text = reason.value if reason is not None else None
        if not written.is_success:
            await self._record(
                caller, action, audit_target, AuditOutcome.FAILED, _audit_code(written.error_code), reason=reason_text
            )
            return _relay(written)
        if written.data is not None and not written.data.committed:
            await self._record(caller, action, audit_target, AuditOutcome.REFUSED, ErrorCode.WRITE_CONFLICT, reason=reason_text)
            return OperationResult.transient_error(
                message="the link or its claim changed during the write", error_code=ErrorCode.WRITE_CONFLICT
            )
        await self._record(caller, action, audit_target, AuditOutcome.APPLIED, reason=reason_text)
        return OperationResult.success()

    async def _other_identities(
        self, person_id: str, identity: Identity, now: datetime
    ) -> OperationResult[tuple[bool, list[RecordWrite]]]:
        """Whether another identity of the person is held by it and active, with a guard on each claim as read.

        Each guard touches the claim under the holder and active state just read, so a write that
        decides the person's status from them fails whole when any of them changed meanwhile.
        """
        linked = await self.links(person_id)
        if not linked.is_success:
            return _relay(linked)
        any_active = False
        guards: list[RecordWrite] = []
        for link in linked.data or ():
            if not isinstance(link.target, Identity) or link.target == identity:
                continue
            read = await asyncio.to_thread(self._records.get, self._table, claim_key(link.target))
            if read.status is OperationStatus.NOT_FOUND:
                continue
            if not read.is_success:
                return _relay(read)
            claim = read.data or {}
            if claim.get(PERSON_ID) != person_id:
                continue
            state = claim.get(IDP_ACTIVE)
            any_active = any_active or state is not False
            guards.append(
                UpdateRecord(
                    self._table,
                    claim_key(link.target),
                    [SetAttribute("checked_at", now.isoformat())],
                    expected={PERSON_ID: person_id, IDP_ACTIVE: state if isinstance(state, bool) else None},
                )
            )
        return OperationResult.success(data=(any_active, guards))

    def _link_writes(
        self,
        person_id: str,
        target: LinkTarget,
        provenance: Provenance,
        now: datetime,
        *,
        fingerprint: str | None = None,
        email_key: EmailKey | None = None,
        claim_exists: bool = False,
    ) -> list[RecordWrite]:
        """Claim the target if no person holds it, then put the link; the claim's guard serialises claimants.

        An existing claim item (an imported account) is updated, so the attributes it holds stay.
        """
        link = {**link_key(person_id, target), "provenance": provenance.value, "linked_at": now.isoformat()}
        if claim_exists:
            changes = [SetAttribute(PERSON_ID, person_id), SetAttribute("claimed_at", now.isoformat())]
            claim_write: RecordWrite = UpdateRecord(self._table, claim_key(target), changes, expected={PERSON_ID: None})
            return [claim_write, PutRecord(self._table, link)]
        claim = {**claim_key(target), PERSON_ID: person_id, "claimed_at": now.isoformat()}
        if fingerprint:
            claim[PROFILE_FINGERPRINT] = fingerprint
        if email_key:
            claim[EMAIL_KEY] = email_key.value
        return [PutRecord(self._table, claim, Expected({PERSON_ID: None})), PutRecord(self._table, link)]

    async def _existing_link(self, person_id: str, target: LinkTarget) -> Link | None:
        """The person's current link to the target, when the claim names the person; else ``None``."""
        holder = await self._holder(target)
        if not holder.is_success or holder.data != person_id:
            return None
        read = await asyncio.to_thread(self._records.get, self._table, link_key(person_id, target))
        if not read.is_success or read.data is None or REMOVED_AT in read.data:
            return None
        return self._link_from(read.data)

    async def _holder(self, target: LinkTarget) -> OperationResult[str | None]:
        read = await asyncio.to_thread(self._records.get, self._table, claim_key(target))
        if read.status is OperationStatus.NOT_FOUND:
            return OperationResult.success(data=None)
        if not read.is_success:
            return _relay(read)
        holder = (read.data or {}).get(PERSON_ID)
        return OperationResult.success(data=holder if isinstance(holder, str) else None)

    def _link_from(self, item: dict[str, Any]) -> Link | None:
        """The link an item holds, or ``None`` for any other item; an unreadable link is logged and skipped."""
        target = parse_link_sort(str(item.get(SORT, "")))
        if target is None:
            if str(item.get(SORT, "")).startswith(("identity#", "account#")):
                logger.warning(LINK_RECORD_UNREADABLE, partition=item.get(PARTITION), sort=item.get(SORT))
            return None
        try:
            flag = item.get(FLAG_REASON)
            return Link(
                target=target,
                provenance=Provenance(item["provenance"]),
                linked_at=datetime.fromisoformat(item["linked_at"]),
                flag_reason=FlagReason(flag) if flag is not None else None,
            )
        except KeyError, TypeError, ValueError:
            logger.warning(LINK_RECORD_UNREADABLE, partition=item.get(PARTITION), sort=item.get(SORT))
            return None

    def _link_target(self, person_id: str, target: LinkTarget) -> AuditTarget:
        return AuditTarget(kind=LINK_TARGET, id=f"{person_id}/{link_sort(target)}")

    async def _write(self, writes: Sequence[RecordWrite]) -> OperationResult[AtomicWriteResult]:
        return await asyncio.to_thread(self._records.write_atomically, writes)

    async def _record(
        self,
        caller: AuditCaller,
        action: str,
        target: AuditTarget,
        outcome: AuditOutcome,
        error_code: ErrorCode | None = None,
        *,
        reason: str | None = None,
    ) -> None:
        """Record one audit event; the trail logs its own failure, and the write's result stands."""
        await self._audit.record(
            AuditEvent(
                actor=caller.actor,
                action=action,
                target=target,
                outcome=outcome,
                surface=caller.surface,
                occurred_at=self._clock(),
                error_code=error_code,
                source_address=caller.source_address,
                reason=reason,
            )
        )
