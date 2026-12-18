"""Behavior tests for the incident member store: one item per member added by hand, under its incident.

The store runs over InMemoryRecordStore, whose item layout is read back to pin the keys the
deployed table declares (terraform/dynamodb.tf, read as text); a backend failure comes from a
MagicMock RecordStore. The configured default must name the deployed table.
"""

import re
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.records import KeySchema, RecordStore
from features.incident.common.settings import IncidentCoreSettings
from features.incident.core.api import IncidentMember, MemberSource
from features.incident.core.store import RecordMemberStore, members_table
from infrastructure.records.in_memory import InMemoryRecordStore

pytestmark = pytest.mark.unit

REPOSITORY = Path(__file__).resolve().parents[6]
TERRAFORM = REPOSITORY / "terraform" / "dynamodb.tf"
BASE_CONFIG = REPOSITORY / "app" / "config" / "base.toml"
TABLE = members_table("members")
AT = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)


def _member(person_id: str = "person-b", incident_id: str = "inc-1") -> IncidentMember:
    return IncidentMember(
        incident_id=incident_id, person_id=person_id, source=MemberSource.ADDED, added_by="person-a", added_at=AT
    )


def test_the_table_is_keyed_by_incident_then_person_as_terraform_declares() -> None:
    """Partition PK (the incident id), sort SK (the person id), the keys of sre_bot_incident_members."""
    text = TERRAFORM.read_text(encoding="utf-8")
    match = re.search(r'resource "aws_dynamodb_table" "sre_bot_incident_members" \{(.*?)\n\}', text, re.DOTALL)
    assert match is not None

    assert TABLE.name == "members"
    assert TABLE.key == KeySchema(partition="PK", sort="SK")
    assert re.search(r'^  hash_key\s*=\s*"PK"$', match.group(1), re.MULTILINE)
    assert re.search(r'^  range_key\s*=\s*"SK"$', match.group(1), re.MULTILINE)


def test_the_configured_default_names_the_deployed_table() -> None:
    """The setting's default and the base file both name sre_bot_incident_members."""
    base = tomllib.loads(BASE_CONFIG.read_text(encoding="utf-8"))

    assert IncidentCoreSettings.model_fields["members_table"].default == "sre_bot_incident_members"
    assert base["incident_core"]["members_table"] == "sre_bot_incident_members"


async def test_add_stores_the_member_under_its_incident_and_person() -> None:
    """The item holds the incident id and person id as keys, and who added them, when and why."""
    records = InMemoryRecordStore()
    store = RecordMemberStore(records, TABLE)

    added = await store.add(_member())

    assert added.is_success and added.data is True
    item = records.get(TABLE, {"PK": "inc-1", "SK": "person-b"}).data
    assert item == {
        "PK": "inc-1",
        "SK": "person-b",
        "source": "added",
        "added_by": "person-a",
        "added_at": "2026-12-18T16:00:00+00:00",
    }


async def test_adding_a_member_already_stored_writes_nothing_and_says_so() -> None:
    """A second add keeps the first item and answers False: the person was already a member."""
    records = InMemoryRecordStore()
    store = RecordMemberStore(records, TABLE)
    await store.add(_member())

    again = await store.add(IncidentMember("inc-1", "person-b", MemberSource.ADDED, "person-z", AT))

    assert again.is_success and again.data is False
    assert (await store.get("inc-1", "person-b")).data == _member()


async def test_get_answers_none_for_a_person_who_is_no_member() -> None:
    """A missing item is success with None, never NOT_FOUND."""
    store = RecordMemberStore(InMemoryRecordStore(), TABLE)

    result = await store.get("inc-1", "person-x")

    assert result.is_success and result.data is None


async def test_list_returns_the_incidents_members_by_person_id_and_no_other_incidents() -> None:
    """One query on the incident; another incident's member is not listed."""
    store = RecordMemberStore(InMemoryRecordStore(), TABLE)
    for person in ("person-c", "person-a", "person-b"):
        await store.add(_member(person))
    await store.add(_member("person-d", incident_id="inc-2"))

    result = await store.list_for_incident("inc-1")

    assert result.is_success
    assert [member.person_id for member in result.data or ()] == ["person-a", "person-b", "person-c"]


async def test_remove_deletes_the_member_and_removing_an_absent_one_succeeds() -> None:
    """After remove, get answers None; a second remove is still a success."""
    store = RecordMemberStore(InMemoryRecordStore(), TABLE)
    await store.add(_member())

    assert (await store.remove("inc-1", "person-b")).is_success
    assert (await store.get("inc-1", "person-b")).data is None
    assert (await store.remove("inc-1", "person-b")).is_success


async def test_a_backend_failure_is_a_classified_error_never_an_exception() -> None:
    """The backend's status, code and retry hint carry through with a generic message; NOT_FOUND becomes permanent."""
    records = MagicMock(spec=RecordStore)
    records.get.return_value = OperationResult.transient_error("throttled", ErrorCode.RATE_LIMITED, retry_after=2)
    records.put_if_not_exists.return_value = OperationResult.error(OperationStatus.NOT_FOUND, "no table")
    store = RecordMemberStore(records, TABLE)

    read = await store.get("inc-1", "person-b")
    write = await store.add(_member())

    assert read.status is OperationStatus.TRANSIENT_ERROR and read.retry_after == 2
    assert read.error_code == ErrorCode.RATE_LIMITED
    assert write.status is OperationStatus.PERMANENT_ERROR


async def test_an_unreadable_item_fails_the_read() -> None:
    """An item with an unknown source or a naive time is a permanent error, never a member."""
    records = InMemoryRecordStore()
    records.put(TABLE, {"PK": "inc-1", "SK": "person-b", "source": "guessed", "added_by": "p", "added_at": AT.isoformat()})
    store = RecordMemberStore(records, TABLE)

    result = await store.get("inc-1", "person-b")

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INCIDENT_MEMBER_UNREADABLE


def test_a_member_needs_both_ids_and_an_aware_time() -> None:
    """Empty ids or a naive added_at are refused at construction."""
    with pytest.raises(ValueError):
        IncidentMember("", "person-b", MemberSource.ADDED, "person-a", AT)
    with pytest.raises(ValueError):
        IncidentMember("inc-1", "person-b", MemberSource.ADDED, "person-a", datetime(2026, 12, 18))
