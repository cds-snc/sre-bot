"""Behavior tests for declaring a managed kind, its item keys and the table its retention picks.

A kind's names become key, file and audit-action segments, so names the content root or the audit
action would refuse fail at declaration. A scope or item id is a key segment and, on export, a folder
or file name, so it follows the provisioned-content id pattern.
"""

import pytest
from pydantic import BaseModel

from capabilities.managed_content.api import MAX_VERSION, ExpiresAt, ItemKey, KeepVersions, ManagedKind
from capabilities.managed_content.providers import table_name_for
from tests.unit.capabilities.managed_content.kinds import LEAVE, NOTES, Note, settings

pytestmark = pytest.mark.unit


def test_the_kind_id_joins_owner_and_plural_name() -> None:
    """The kind is named <owner>/<kind>, as provisioned content files name theirs."""
    assert NOTES.kind_id == "example/notes"
    assert not NOTES.expiring and LEAVE.expiring


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("owner", "Example"),
        ("owner", "schemas"),
        ("name", "notes_list"),
        ("entity", "note-item"),
        ("permission", "Not A Permission"),
        ("schema_version", 0),
    ],
)
def test_a_malformed_declaration_is_refused(field: str, value: object) -> None:
    """Owner and entity are snake case, the name kebab case, the permission a dotted id, versions from 1."""
    values: dict[str, object] = {
        "owner": "example",
        "name": "notes",
        "entity": "note",
        "model": Note,
        "schema_version": 1,
        "permission": "example.notes.manage",
        "retention": KeepVersions(3),
    }
    with pytest.raises(ValueError):
        ManagedKind(**(values | {field: value}))  # type: ignore[arg-type]


def test_a_model_using_the_file_header_names_is_refused() -> None:
    """A model field named kind or version would collide with an exported file's header."""

    class Clashing(BaseModel):
        kind: str

    with pytest.raises(ValueError, match="kind"):
        ManagedKind(
            owner="example",
            name="clashes",
            entity="clash",
            model=Clashing,
            schema_version=1,
            permission="example.clashes.manage",
            retention=KeepVersions(1),
        )


@pytest.mark.parametrize("segment", ["", "a#b", "a/b", "a.b", "Upper", "-lead", "x" * 65])
def test_an_item_key_segment_must_be_a_content_id(segment: str) -> None:
    """Lowercase letters, digits, underscore and hyphen only, up to 64 characters, as a provisioned file's id."""
    with pytest.raises(ValueError):
        ItemKey(scope=segment, item_id="a")
    with pytest.raises(ValueError):
        ItemKey(scope="a", item_id=segment)


def test_non_public_must_name_model_fields() -> None:
    """A non-public field the model does not have is a declaration error, not a silent no-op."""
    with pytest.raises(ValueError, match="non_public"):
        ManagedKind(
            owner="example",
            name="notes",
            entity="note",
            model=Note,
            schema_version=1,
            permission="example.notes.manage",
            retention=KeepVersions(1),
            non_public=frozenset({"token"}),
        )


def test_a_version_count_is_at_least_one() -> None:
    """A kind keeps at least its latest version."""
    with pytest.raises(ValueError):
        KeepVersions(0)


def test_retention_picks_the_table() -> None:
    """A kind with an expiry uses the expiring table's setting, any other kind the versioned one."""
    slice_ = settings(versioned_table_name="versioned", expiring_table_name="expiring")

    assert table_name_for(NOTES, slice_) == "versioned"
    assert table_name_for(LEAVE, slice_) == "expiring"
    assert isinstance(LEAVE.retention, ExpiresAt)


def test_the_last_version_is_six_digits() -> None:
    """Six digits is the key width, so the last version is 999999."""
    assert MAX_VERSION == 999_999
