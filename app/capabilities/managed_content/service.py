"""The one write path of a managed kind, its readers and its export (decisions/managed-content.md).

Every change goes through ``ManagedWriter``, in this order:

1. authorize: the kind's permission through the Authorizer, before anything is read; without it,
   the kind's object check over the key, the item as it stands and as proposed (self-service), when
   the kind has one, before the proposal's validity is reported (AIP-211: authorization before
   validation); a hidden item answers NOT_FOUND and a refusal discloses no model, version or set;
2. validate the item against the kind's model, and compute its expiry;
3. check the scope's effective set with the change applied;
4. append version n+1 by a conditional create;
5. audit, after the commit (decisions/observability.md, Audit records).

A write that names the version it was based on gets one attempt: a moved item or a lost create is
PRECONDITION_FAILED. One that names none re-reads and re-checks on a lost create, up to
``write_attempts``, then answers WRITE_CONFLICT (decisions/errors-and-http.md Conditional requests,
outbound-clients.md recompute). Every refusal after the permission check is audited, except the
authorizer's own denial, which is its ``authorization_decision`` record.

Readers treat stored versions as untrusted: an expired version or one the model cannot read is
skipped, the latter with a WARNING, and a tombstone reads as absent.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, cast

import structlog
import yaml
from pydantic import BaseModel, ValidationError

from capabilities.audit.api import AuditCaller, AuditEvent, AuditOutcome, AuditTarget, AuditTrail
from capabilities.managed_content.domain import (
    MAX_VERSION,
    ExpiresAt,
    ExportedFile,
    ItemKey,
    ItemVersion,
    KeepVersions,
    ManagedKind,
    ObjectAccess,
    StoredVersion,
)
from capabilities.managed_content.settings import ManagedContentSettings
from capabilities.managed_content.store import VersionStore
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult, OperationStatus
from contracts.records import SortOrder
from contracts.security import Authorizer

logger = structlog.get_logger()

ITEM_INVALID = "managed_content_item_invalid"
PRUNE_FAILED = "managed_content_prune_failed"

_DENIED = "the caller may not change this item"
_ABSENT = "no such item"
_MOVED = "the item changed since the version the change was based on; read it and try again"
_CONFLICT = "the item kept changing while it was written; read it and try again"
_LAST_VERSION = "the item has reached its last version and takes no more changes"
_EXPIRED = "the item's expiry has already passed"


class _Change(StrEnum):
    """What a request asks of an item."""

    WRITE = "write"
    DELETE = "delete"
    RESTORE = "restore"


@dataclass(frozen=True, slots=True)
class _Request:
    """One change: a write's payload or a restore's source version."""

    change: _Change
    payload: Mapping[str, Any] | None = None
    source: int | None = None


class _Refusal(Exception):
    """A refusal found while planning one attempt: the answer's status, code and message."""

    def __init__(self, status: OperationStatus, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _error_types(error: ValidationError) -> list[str]:
    """Each failing field and its error type, never the input value."""
    return [f"{'.'.join(str(part) for part in detail['loc']) or '<item>'}: {detail['type']}" for detail in error.errors()]


def _audit_code(code: str | None) -> ErrorCode:
    return ErrorCode(code) if code is not None and code in ErrorCode.__members__.values() else ErrorCode.UNEXPECTED_ERROR


def _relay[R](result: OperationResult[Any]) -> OperationResult[R]:
    return OperationResult.error(result.status, result.message or "the version store failed", result.error_code)


class ManagedWriter[T: BaseModel]:
    """One kind's write service and readers over its version store."""

    def __init__(
        self,
        kind: ManagedKind[T],
        *,
        versions: VersionStore,
        audit: AuditTrail,
        authorizer: Authorizer,
        settings: ManagedContentSettings,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._kind = kind
        self._versions = versions
        self._audit = audit
        self._authorizer = authorizer
        self._settings = settings
        self._clock = clock

    @property
    def kind(self) -> ManagedKind[T]:
        """The kind this writer serves."""
        return self._kind

    async def latest(self, key: ItemKey) -> OperationResult[ItemVersion[T] | None]:
        """The item's live latest version; None when absent, deleted, expired or unreadable."""
        read = await self._versions.newest(self._kind.kind_id, key)
        if not read.is_success:
            return _relay(read)
        return OperationResult.success(data=self._live(read.data))

    async def history(self, key: ItemKey) -> OperationResult[tuple[ItemVersion[T], ...]]:
        """The item's versions newest first, tombstones included, expired and unreadable ones skipped."""
        read = await self._versions.item_versions(self._kind.kind_id, key)
        if not read.is_success:
            return _relay(read)
        now = self._clock()
        parsed = (self._parse(stored) for stored in read.data or () if not stored.expired(now))
        return OperationResult.success(data=tuple(version for version in parsed if version is not None))

    async def list_scope(self, scope: str) -> OperationResult[tuple[ItemVersion[T], ...]]:
        """The live latest version of each item of the scope, by item id."""
        read = await self._versions.scope_versions(self._kind.kind_id, scope)
        if not read.is_success:
            return _relay(read)
        newest: dict[str, StoredVersion] = {}
        for stored in read.data or ():
            newest[stored.key.item_id] = stored
        live = (self._live(newest[item_id]) for item_id in sorted(newest))
        return OperationResult.success(data=tuple(version for version in live if version is not None))

    async def export(self, scopes: Sequence[str]) -> OperationResult[tuple[ExportedFile, ...]]:
        """The live items of the named scopes as provisioned-content YAML files.

        Each file carries the ContentDocument header (``kind``, ``version``, ``id`` equal to the file
        name) and the item's fields, without server fields and without the kind's non-public fields.
        """
        files: list[ExportedFile] = []
        for scope in scopes:
            listed = await self.list_scope(scope)
            if not listed.is_success:
                return _relay(listed)
            for version in listed.data or ():
                item = cast(T, version.item)
                header = {"kind": self._kind.kind_id, "version": self._kind.schema_version, "id": version.key.item_id}
                document = header | item.model_dump(mode="json", exclude=set(self._kind.non_public))
                path = f"{self._kind.kind_id}/{scope}/{version.key.item_id}.yaml"
                files.append(ExportedFile(path=path, text=yaml.safe_dump(document, sort_keys=False, allow_unicode=True)))
        return OperationResult.success(data=tuple(files))

    async def write(
        self,
        caller: AuditCaller,
        key: ItemKey,
        payload: Mapping[str, Any],
        *,
        based_on: int | None = None,
        reason: str | None = None,
    ) -> OperationResult[ItemVersion[T]]:
        """Store ``payload`` as the item's next version: ``create`` when it is absent, ``update`` otherwise.

        ``based_on`` is the live version the caller was shown, 0 for an absent item.
        """
        return await self._apply(caller, key, _Request(_Change.WRITE, payload=payload), based_on, reason)

    async def delete(
        self, caller: AuditCaller, key: ItemKey, *, based_on: int | None = None, reason: str | None = None
    ) -> OperationResult[ItemVersion[T]]:
        """Append a tombstone; NOT_FOUND when the item is absent."""
        return await self._apply(caller, key, _Request(_Change.DELETE), based_on, reason)

    async def restore(
        self, caller: AuditCaller, key: ItemKey, version: int, *, based_on: int | None = None, reason: str | None = None
    ) -> OperationResult[ItemVersion[T]]:
        """Append a copy of ``version`` through every check; NOT_FOUND when it holds no live item."""
        return await self._apply(caller, key, _Request(_Change.RESTORE, source=version), based_on, reason)

    async def _apply(
        self,
        caller: AuditCaller,
        key: ItemKey,
        request: _Request,
        based_on: int | None,
        reason: str | None,
    ) -> OperationResult[ItemVersion[T]]:
        # The permission comes first: nothing is read for a caller the kind's permission and object check refuse.
        granted = await self._authorizer.require(caller.actor, self._kind.permission)
        if not granted.is_success and (granted.error_code != ErrorCode.PERMISSION_DENIED or self._kind.object_check is None):
            return _relay(granted)
        attempts = 1 if based_on is not None else self._settings.write_attempts
        verb = None if request.change is _Change.WRITE else request.change.value
        action, live_version = verb or "update", None
        for _ in range(attempts):
            newest = await self._versions.newest(self._kind.kind_id, key)
            if not newest.is_success:
                return await self._failed(caller, action, key, live_version, newest)
            current = self._live(newest.data)
            live_version = None if current is None else current.version
            action = verb or ("update" if current is not None else "create")
            try:
                stored = await self._plan(caller, key, newest.data, current, request, based_on, granted.is_success)
            except _Refusal as refusal:
                return await self._refuse(caller, action, key, live_version, refusal)
            created = await self._versions.create(self._kind.kind_id, stored)
            if not created.is_success:
                return await self._failed(caller, action, key, live_version, created)
            if created.data:
                return await self._applied(caller, action, stored, reason)
        if based_on is not None:
            lost = _Refusal(OperationStatus.PERMANENT_ERROR, ErrorCode.PRECONDITION_FAILED, _MOVED)
        else:
            lost = _Refusal(OperationStatus.PERMANENT_ERROR, ErrorCode.WRITE_CONFLICT, _CONFLICT)
        return await self._refuse(caller, action, key, live_version, lost)

    async def _plan(
        self,
        caller: AuditCaller,
        key: ItemKey,
        newest: StoredVersion | None,
        current: ItemVersion[T] | None,
        request: _Request,
        based_on: int | None,
        permitted: bool,
    ) -> StoredVersion:
        """The next version from what is stored now, or the refusal raised.

        For a caller without the permission the kind's object check answers first, so a hidden item
        is not found and a refused caller learns nothing of the model, the versions or the set.
        """
        payload = await self._payload(key, request)
        proposed, invalid = self._read_proposal(payload)
        if not permitted:
            readable = request.change is _Change.DELETE or proposed is not None
            await self._check_object(caller, key, current, proposed, readable=readable)
        if (request.change is _Change.DELETE and current is None) or (request.change is _Change.RESTORE and payload is None):
            raise _Refusal(OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND, _ABSENT)
        if invalid is not None:
            message = "the item is not valid: " + "; ".join(_error_types(invalid))
            raise _Refusal(OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_REQUEST, message)
        if based_on is not None and based_on != (0 if current is None else current.version):
            raise _Refusal(OperationStatus.PERMANENT_ERROR, ErrorCode.PRECONDITION_FAILED, _MOVED)
        n = (0 if newest is None else newest.version) + 1
        if n > MAX_VERSION:
            raise _Refusal(OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_STATE, _LAST_VERSION)
        expires_at = self._expiry(proposed, current)
        if expires_at is not None and expires_at <= self._clock():
            raise _Refusal(OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_STATE, _EXPIRED)
        await self._check_set(key, proposed)
        return StoredVersion(
            key=key,
            version=n,
            body=None if proposed is None else proposed.model_dump(mode="json"),
            schema_version=self._kind.schema_version,
            actor=caller.actor,
            written_at=self._clock(),
            expires_at=expires_at,
        )

    async def _payload(self, key: ItemKey, request: _Request) -> Mapping[str, Any] | None:
        """The proposed body: the caller's for a write, none for a deletion, the source version's for a restore.

        A restore's source that is absent, a tombstone or expired proposes nothing.
        """
        if request.change is not _Change.RESTORE or request.source is None:
            return request.payload
        source = await self._versions.version(self._kind.kind_id, key, request.source)
        if not source.is_success:
            raise _Refusal(source.status, _audit_code(source.error_code), source.message or "the version could not be read")
        old = source.data
        return None if old is None or old.body is None or old.expired(self._clock()) else old.body

    def _read_proposal(self, payload: Mapping[str, Any] | None) -> tuple[T | None, ValidationError | None]:
        if payload is None:
            return None, None
        try:
            return self._kind.model.model_validate(payload), None
        except ValidationError as error:
            return None, error

    async def _check_object(
        self, caller: AuditCaller, key: ItemKey, current: ItemVersion[T] | None, proposed: T | None, *, readable: bool
    ) -> None:
        """The kind's answer for a caller without the permission; an unreadable proposal is never allowed."""
        check = self._kind.object_check
        if check is None:
            raise _Refusal(OperationStatus.UNAUTHORIZED, ErrorCode.PERMISSION_DENIED, _DENIED)
        access = await check(caller.actor, key, None if current is None else current.item, proposed)
        if access is ObjectAccess.HIDDEN:
            raise _Refusal(OperationStatus.NOT_FOUND, ErrorCode.NOT_FOUND, _ABSENT)
        if access is not ObjectAccess.ALLOWED or not readable:
            raise _Refusal(OperationStatus.UNAUTHORIZED, ErrorCode.PERMISSION_DENIED, _DENIED)

    def _expiry(self, proposed: T | None, current: ItemVersion[T] | None) -> datetime | None:
        retention = self._kind.retention
        if not isinstance(retention, ExpiresAt):
            return None
        if proposed is not None:
            return retention.expires_at(proposed)
        # A tombstone keeps the deleted item's expiry, so the purge takes it with the rest.
        return None if current is None else current.expires_at

    async def _check_set(self, key: ItemKey, proposed: T | None) -> None:
        check = self._kind.set_check
        if check is None:
            return
        listed = await self.list_scope(key.scope)
        if not listed.is_success:
            raise _Refusal(listed.status, _audit_code(listed.error_code), listed.message or "the scope could not be read")
        items = {version.key.item_id: cast(T, version.item) for version in listed.data or ()}
        if proposed is None:
            items.pop(key.item_id, None)
        else:
            items[key.item_id] = proposed
        refusal = await check(items, key.item_id)
        if refusal is not None:
            raise _Refusal(OperationStatus.PERMANENT_ERROR, ErrorCode.INVALID_STATE, refusal)

    def _live(self, stored: StoredVersion | None) -> ItemVersion[T] | None:
        if stored is None or stored.body is None or stored.expired(self._clock()):
            return None
        return self._parse(stored)

    def _parse(self, stored: StoredVersion) -> ItemVersion[T] | None:
        item: T | None = None
        if stored.body is not None:
            try:
                item = self._kind.model.model_validate(stored.body)
            except ValidationError as error:
                logger.warning(
                    ITEM_INVALID,
                    kind=self._kind.kind_id,
                    scope=stored.key.scope,
                    item_id=stored.key.item_id,
                    version=stored.version,
                    error_types=_error_types(error),
                )
                return None
        return ItemVersion(
            key=stored.key,
            version=stored.version,
            item=item,
            actor=stored.actor,
            written_at=stored.written_at,
            expires_at=stored.expires_at,
        )

    async def _applied(
        self, caller: AuditCaller, action: str, stored: StoredVersion, reason: str | None
    ) -> OperationResult[ItemVersion[T]]:
        await self._record(caller, action, stored.key, stored.version, None, reason, AuditOutcome.APPLIED)
        logger.info(
            "managed_content_written",
            kind=self._kind.kind_id,
            scope=stored.key.scope,
            item_id=stored.key.item_id,
            version=stored.version,
            action=action,
        )
        if isinstance(self._kind.retention, KeepVersions):
            await self._prune(stored.key, stored.version - self._kind.retention.count)
        return OperationResult.success(data=cast(ItemVersion[T], self._parse(stored)))

    async def _prune(self, key: ItemKey, through: int) -> None:
        """Delete versions up to ``through``, best effort: a failure is a WARNING and the next write retries."""
        if through < 1:
            return
        read = await self._versions.item_versions(self._kind.kind_id, key, order=SortOrder.ASC)
        failure = None if read.is_success else read.error_code
        for stored in read.data or () if read.is_success else ():
            if stored.version > through:
                break
            removed = await self._versions.remove(self._kind.kind_id, key, stored.version)
            if not removed.is_success:
                failure = removed.error_code
                break
        if failure is not None or not read.is_success:
            logger.warning(PRUNE_FAILED, kind=self._kind.kind_id, scope=key.scope, item_id=key.item_id, error_code=failure)

    async def _refuse(
        self, caller: AuditCaller, action: str, key: ItemKey, revision: int | None, refusal: _Refusal
    ) -> OperationResult[ItemVersion[T]]:
        await self._record(caller, action, key, revision, refusal.code, refusal.message, AuditOutcome.REFUSED)
        logger.info(
            "managed_content_refused",
            kind=self._kind.kind_id,
            scope=key.scope,
            item_id=key.item_id,
            action=action,
            error_code=refusal.code.value,
        )
        return OperationResult.error(refusal.status, refusal.message, refusal.code)

    async def _failed(
        self, caller: AuditCaller, action: str, key: ItemKey, revision: int | None, result: OperationResult[Any]
    ) -> OperationResult[ItemVersion[T]]:
        await self._record(caller, action, key, revision, _audit_code(result.error_code), None, AuditOutcome.FAILED)
        return _relay(result)

    async def _record(
        self,
        caller: AuditCaller,
        action: str,
        key: ItemKey,
        revision: int | None,
        code: ErrorCode | None,
        reason: str | None,
        outcome: AuditOutcome,
    ) -> None:
        # A failed audit store write is logged by the trail with the whole event and never undoes the change.
        await self._audit.record(
            AuditEvent(
                actor=caller.actor,
                action=self._kind.action(action),
                target=AuditTarget(kind=self._kind.kind_id, id=f"{key.scope}/{key.item_id}", revision=revision),
                outcome=outcome,
                surface=caller.surface,
                occurred_at=self._clock(),
                error_code=code,
                reason=reason,
                source_address=caller.source_address,
            )
        )
