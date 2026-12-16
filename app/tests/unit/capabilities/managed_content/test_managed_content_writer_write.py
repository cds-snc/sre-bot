"""Behavior tests for ManagedWriter.write: the checks in order, the version appended and the audit record.

The writer runs over the in-memory record store, the in-memory audit trail and a static
authorizer, so every assertion reads what was stored and what was audited. A concurrent writer
is simulated by a record store that stores a competing version just before the writer's create.
"""

from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.audit.adapters.in_memory import InMemoryAuditTrail
from capabilities.audit.api import AuditCaller, AuditOutcome, AuditSurface
from capabilities.managed_content.api import MAX_VERSION, ItemKey
from capabilities.managed_content.store import managed_content_table
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.records import RecordQuery, RecordTable
from infrastructure.records.in_memory import InMemoryRecordStore
from tests.unit.capabilities.managed_content.kinds import ADMIN, AUTHOR, LEAVE, NOTES, STRANGER, writer

pytestmark = pytest.mark.unit

KEY = ItemKey(scope="team-a", item_id="standup")
TABLE = managed_content_table("sre_bot_managed_content")
AS_ADMIN = AuditCaller(actor=ADMIN, surface=AuditSurface.CHAT)
AS_AUTHOR = AuditCaller(actor=AUTHOR, surface=AuditSurface.CHAT)
AS_STRANGER = AuditCaller(actor=STRANGER, surface=AuditSurface.API, source_address="192.0.2.1")


def _note(title: str = "Daily standup", author: str = "UAUTHOR") -> dict[str, Any]:
    return {"title": title, "author": author}


def _stored(records: InMemoryRecordStore, scope: str = "team-a") -> list[str]:
    return [item["version_key"] for item in (records.query(TABLE, RecordQuery(partition=f"example/notes#{scope}")).data or [])]


class Racing(InMemoryRecordStore):
    """Stores a competing version of the same key just before the first ``races`` creates."""

    def __init__(self, races: int) -> None:
        super().__init__()
        self._races = races

    def put_if_not_exists(self, table: RecordTable, item: dict[str, Any]) -> OperationResult:
        if self._races > 0:
            self._races -= 1
            super().put_if_not_exists(table, item | {"body": {"title": f"rival {self._races}", "author": "UADMIN"}})
        return super().put_if_not_exists(table, item)


async def test_an_applied_write_appends_version_one_and_audits_a_create() -> None:
    """The first write stores <id>#v#000001 and records an applied create naming kind, item and version."""
    records, audit = InMemoryRecordStore(), InMemoryAuditTrail()

    result = await writer(NOTES, records=records, audit=audit).write(AS_ADMIN, KEY, _note(), reason="new ritual")

    assert result.is_success and result.data is not None and result.data.version == 1
    assert _stored(records) == ["standup#v#000001"]
    [event] = audit.events
    assert (event.action, event.outcome, event.reason) == ("example.note.create", AuditOutcome.APPLIED, "new ritual")
    assert (event.target.kind, event.target.id, event.target.revision) == ("example/notes", "team-a/standup", 1)
    assert event.actor == ADMIN and event.surface is AuditSurface.CHAT


async def test_a_second_write_appends_the_next_version_and_audits_an_update() -> None:
    """A change never overwrites: version 2 is added beside version 1."""
    records, audit = InMemoryRecordStore(), InMemoryAuditTrail()
    managed = writer(NOTES, records=records, audit=audit)
    await managed.write(AS_ADMIN, KEY, _note())

    result = await managed.write(AS_ADMIN, KEY, _note("Weekly standup"))

    assert result.data is not None and result.data.version == 2 and result.data.item is not None
    assert result.data.item.title == "Weekly standup"
    assert _stored(records) == ["standup#v#000001", "standup#v#000002"]
    assert [e.action for e in audit.events] == ["example.note.create", "example.note.update"]


async def test_a_permission_refusal_is_the_authorizers_record_only_when_the_kind_has_no_object_check() -> None:
    """Without an object check, the authorizer's refusal is returned as is: nothing stored, nothing audited."""
    records, audit = InMemoryRecordStore(), InMemoryAuditTrail()

    result = await writer(LEAVE, records=records, audit=audit).write(AS_STRANGER, KEY, {"member": "U1", "last_day": "2026-12-20"})

    assert result.status is OperationStatus.UNAUTHORIZED and result.error_code == ErrorCode.PERMISSION_DENIED
    assert records.read_all(managed_content_table("sre_bot_managed_content_expiring"), max_items=10).data == []
    assert audit.events == []


async def test_the_object_check_lets_an_author_write_without_the_permission() -> None:
    """Self-service: the kind's object check allows the note's author."""
    records = InMemoryRecordStore()

    result = await writer(NOTES, records=records).write(AS_AUTHOR, KEY, _note(author="UAUTHOR"))

    assert result.is_success
    assert _stored(records) == ["standup#v#000001"]


async def test_an_object_check_refusal_stores_nothing_and_is_audited() -> None:
    """The kind's refusal is its own decision, so it is audited as refused with PERMISSION_DENIED."""
    records, audit = InMemoryRecordStore(), InMemoryAuditTrail()

    result = await writer(NOTES, records=records, audit=audit).write(AS_STRANGER, KEY, _note(author="UAUTHOR"))

    assert result.status is OperationStatus.UNAUTHORIZED and result.error_code == ErrorCode.PERMISSION_DENIED
    assert _stored(records) == []
    [event] = audit.events
    assert event.outcome is AuditOutcome.REFUSED and event.error_code is ErrorCode.PERMISSION_DENIED
    assert event.source_address == "192.0.2.1"


async def test_a_hidden_object_answers_not_found() -> None:
    """An object the caller may not see is refused as absent, never as forbidden."""
    audit = InMemoryAuditTrail()

    result = await writer(NOTES, audit=audit).write(AS_STRANGER, ItemKey(scope="private", item_id="a"), _note())

    assert result.status is OperationStatus.NOT_FOUND and result.error_code == ErrorCode.NOT_FOUND
    assert audit.events[0].error_code is ErrorCode.NOT_FOUND


async def test_a_hidden_object_answers_not_found_whatever_the_payload() -> None:
    """The object check runs before validation, so a malformed body for a hidden item is still not found."""
    result = await writer(NOTES).write(AS_STRANGER, ItemKey(scope="private", item_id="a"), {"title": ""})

    assert result.status is OperationStatus.NOT_FOUND and result.error_code == ErrorCode.NOT_FOUND


async def test_deleting_an_absent_item_without_the_permission_is_denied() -> None:
    """A caller without the permission cannot tell an absent item from one it may not delete."""
    result = await writer(NOTES).delete(AS_STRANGER, KEY)

    assert result.error_code == ErrorCode.PERMISSION_DENIED


async def test_an_invalid_item_without_the_permission_is_refused_without_validation_detail() -> None:
    """A caller without the permission learns nothing of the model from a malformed body."""
    result = await writer(NOTES).write(AS_STRANGER, KEY, {"title": ""})

    assert result.error_code == ErrorCode.PERMISSION_DENIED
    assert "title" not in (result.message or "")


async def test_an_invalid_item_is_refused_naming_fields_never_values() -> None:
    """With the permission, the refusal names each field and its error type and stores nothing."""
    records, audit = InMemoryRecordStore(), InMemoryAuditTrail()

    result = await writer(NOTES, records=records, audit=audit).write(
        AS_ADMIN, KEY, {"title": "x" * 41, "author": "U1", "secret": "hunter2"}
    )

    assert result.status is OperationStatus.PERMANENT_ERROR and result.error_code == ErrorCode.INVALID_REQUEST
    assert "title" in (result.message or "") and "secret" in (result.message or "")
    assert "hunter2" not in (result.message or "") and "x" * 41 not in (result.message or "")
    assert _stored(records) == []
    assert audit.events[0].outcome is AuditOutcome.REFUSED and audit.events[0].error_code is ErrorCode.INVALID_REQUEST


async def test_a_change_that_breaks_the_set_is_refused_and_audited() -> None:
    """The set check sees the scope with the change applied; a duplicate title stores nothing."""
    records, audit = InMemoryRecordStore(), InMemoryAuditTrail()
    managed = writer(NOTES, records=records, audit=audit)
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="other"), _note("Retro"))

    result = await managed.write(AS_ADMIN, KEY, _note("Retro"))

    assert result.error_code == ErrorCode.INVALID_STATE
    assert result.message == "another note of this scope has the same title"
    assert _stored(records) == ["other#v#000001"]
    assert audit.events[-1].outcome is AuditOutcome.REFUSED and audit.events[-1].error_code is ErrorCode.INVALID_STATE


async def test_a_write_based_on_a_version_that_moved_is_a_failed_precondition() -> None:
    """A write that names the version it was shown fails when the item has moved on, storing nothing."""
    records = InMemoryRecordStore()
    managed = writer(NOTES, records=records)
    await managed.write(AS_ADMIN, KEY, _note())
    await managed.write(AS_ADMIN, KEY, _note("Second"))

    result = await managed.write(AS_ADMIN, KEY, _note("Stale"), based_on=1)

    assert result.status is OperationStatus.PERMANENT_ERROR and result.error_code == ErrorCode.PRECONDITION_FAILED
    assert len(_stored(records)) == 2


async def test_a_write_based_on_a_version_that_loses_the_create_is_a_failed_precondition() -> None:
    """Two concurrent writes of the next version: exactly one is stored and the named one is told."""
    records = Racing(races=1)

    result = await writer(NOTES, records=records).write(AS_ADMIN, KEY, _note(), based_on=0)

    assert result.error_code == ErrorCode.PRECONDITION_FAILED
    assert _stored(records) == ["standup#v#000001"]


async def test_a_write_naming_no_version_recomputes_after_a_lost_create() -> None:
    """With no version named, the writer re-reads, re-checks and appends after the rival's version."""
    records, audit = Racing(races=1), InMemoryAuditTrail()

    result = await writer(NOTES, records=records, audit=audit).write(AS_ADMIN, KEY, _note())

    assert result.data is not None and result.data.version == 2
    assert _stored(records) == ["standup#v#000001", "standup#v#000002"]
    assert [e.target.revision for e in audit.events] == [2]


async def test_a_write_naming_no_version_answers_write_conflict_after_its_attempts() -> None:
    """Every attempt loses its create: WRITE_CONFLICT after write_attempts, audited as refused."""
    records, audit = Racing(races=2), InMemoryAuditTrail()

    result = await writer(NOTES, records=records, audit=audit, write_attempts=2).write(AS_ADMIN, KEY, _note())

    assert result.status is OperationStatus.PERMANENT_ERROR and result.error_code == ErrorCode.WRITE_CONFLICT
    assert _stored(records) == ["standup#v#000001", "standup#v#000002"]
    assert audit.events[-1].error_code is ErrorCode.WRITE_CONFLICT


async def test_a_write_past_the_last_version_is_refused_and_stores_nothing() -> None:
    """At version 999999 the item stops: INVALID_STATE, audited, nothing stored."""
    records, audit = InMemoryRecordStore(), InMemoryAuditTrail()
    managed = writer(NOTES, records=records, audit=audit)
    await managed.write(AS_ADMIN, KEY, _note())
    [first] = records.query(TABLE, RecordQuery(partition="example/notes#team-a")).data or []
    records.put(TABLE, first | {"version_key": f"standup#v#{MAX_VERSION:06d}", "version": MAX_VERSION})

    result = await managed.write(AS_ADMIN, KEY, _note("One more"))

    assert result.error_code == ErrorCode.INVALID_STATE
    assert _stored(records) == ["standup#v#000001", "standup#v#999999"]
    assert audit.events[-1].error_code is ErrorCode.INVALID_STATE


async def test_a_failed_audit_write_keeps_the_write() -> None:
    """The record follows the commit; an audit store failure never undoes the stored version."""
    records = InMemoryRecordStore()

    result = await writer(NOTES, records=records, audit=InMemoryAuditTrail(fail=True)).write(AS_ADMIN, KEY, _note())

    assert result.is_success
    assert _stored(records) == ["standup#v#000001"]


async def test_a_store_failure_on_append_is_returned_and_audited_as_failed() -> None:
    """A create the store could not make is a failed outcome carrying the store's code."""

    class Down(InMemoryRecordStore):
        def put_if_not_exists(self, table: RecordTable, item: dict[str, Any]) -> OperationResult:
            return OperationResult.transient_error(message="throttled", error_code=ErrorCode.RATE_LIMITED)

    audit = InMemoryAuditTrail()

    result = await writer(NOTES, records=Down(), audit=audit).write(AS_ADMIN, KEY, _note())

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert audit.events[0].outcome is AuditOutcome.FAILED and audit.events[0].error_code is ErrorCode.RATE_LIMITED


async def test_a_counted_kind_keeps_only_its_last_versions() -> None:
    """NOTES keeps 3 versions: the fifth write leaves versions 3 to 5."""
    records = InMemoryRecordStore()
    managed = writer(NOTES, records=records)

    for n in range(5):
        await managed.write(AS_ADMIN, KEY, _note(f"Title {n}"))

    assert _stored(records) == ["standup#v#000003", "standup#v#000004", "standup#v#000005"]


async def test_a_failed_prune_keeps_the_write_and_logs_a_warning() -> None:
    """Pruning is best effort after the write: a failed delete is a WARNING and the next write retries it."""

    class NoDelete(InMemoryRecordStore):
        def delete(self, table: RecordTable, key: dict[str, Any]) -> OperationResult:
            return OperationResult.transient_error(message="throttled", error_code=ErrorCode.RATE_LIMITED)

    records = NoDelete()
    managed = writer(NOTES, records=records)
    for n in range(3):
        await managed.write(AS_ADMIN, KEY, _note(f"Title {n}"))

    with capture_logs() as logs:
        result = await managed.write(AS_ADMIN, KEY, _note("Title 3"))

    assert result.is_success and result.data is not None and result.data.version == 4
    assert [log["event"] for log in logs if log["log_level"] == "warning"] == ["managed_content_prune_failed"]


async def test_an_unexpected_authorizer_failure_is_returned_without_a_write() -> None:
    """A transient authorizer answer is not a refusal to audit: it is returned, nothing stored."""

    class Unavailable:
        async def require(self, actor: object, permission_id: str) -> OperationResult[None]:
            return OperationResult.transient_error(message="membership unreadable")

    records, audit = InMemoryRecordStore(), InMemoryAuditTrail()
    managed = writer(NOTES, records=records, audit=audit, authorizer=Unavailable())

    result = await managed.write(AS_ADMIN, KEY, _note())

    assert result.status is OperationStatus.TRANSIENT_ERROR
    assert _stored(records) == [] and audit.events == []
