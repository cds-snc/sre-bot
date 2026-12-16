"""Behavior tests for exporting a managed kind as provisioned-content files.

decisions/provisioned-content.md: YAML, one item per file under <owner>/<kind>/<folder>/<id>.yaml,
each file carrying the ContentDocument header (kind, integer version, and id equal to the file name).
A kind's non-public fields are never exported (organisation-content.md). The export writes no file: it returns
each file's path and text, read back here with yaml.safe_load as the provisioned loader reads them.
"""

from datetime import timedelta

import pytest
import yaml
from pydantic import BaseModel

from capabilities.audit.api import AuditCaller, AuditSurface
from capabilities.managed_content.api import ItemKey, KeepVersions, ManagedKind
from contracts.content import ContentDocument
from tests.unit.capabilities.managed_content.kinds import ADMIN, LEAVE, NOTES, Clock, Note, writer

pytestmark = pytest.mark.unit

AS_ADMIN = AuditCaller(actor=ADMIN, surface=AuditSurface.CHAT)


async def test_export_writes_the_latest_live_item_of_each_named_scope_as_one_yaml_file() -> None:
    """Paths follow owner, kind, scope and id; each file holds kind, version, id and the item's fields only."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="standup"), {"title": "old", "author": "U1"})
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="standup"), {"title": "Standup", "author": "U1"})
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="gone"), {"title": "Gone", "author": "U1"})
    await managed.delete(AS_ADMIN, ItemKey(scope="team-a", item_id="gone"))
    await managed.write(AS_ADMIN, ItemKey(scope="team-b", item_id="retro"), {"title": "Retro", "author": "U2"})
    await managed.write(AS_ADMIN, ItemKey(scope="team-c", item_id="skip"), {"title": "Not asked", "author": "U3"})

    result = await managed.export(["team-a", "team-b"])

    assert result.is_success and result.data is not None
    files = {file.path: yaml.safe_load(file.text) for file in result.data}
    assert files == {
        "example/notes/team-a/standup.yaml": {
            "kind": "example/notes",
            "version": 1,
            "id": "standup",
            "title": "Standup",
            "author": "U1",
        },
        "example/notes/team-b/retro.yaml": {
            "kind": "example/notes",
            "version": 1,
            "id": "retro",
            "title": "Retro",
            "author": "U2",
        },
    }


async def test_an_exported_file_reads_back_as_a_content_document_and_the_kinds_model() -> None:
    """The header validates as the loader's ContentDocument with id equal to the file name; the rest is the item."""
    managed = writer(NOTES)
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="standup"), {"title": "Standup", "author": "U1"})

    [file] = (await managed.export(["team-a"])).data or ()
    document = yaml.safe_load(file.text)

    header = {name: document[name] for name in ("kind", "version", "id")}
    assert ContentDocument.model_validate(header).id == file.path.rsplit("/", 1)[1].removesuffix(".yaml")
    assert Note.model_validate({k: v for k, v in document.items() if k not in header}) == Note(title="Standup", author="U1")


async def test_expired_items_are_not_exported() -> None:
    """An item past its expiry is absent from the export, as from every read."""
    clock = Clock()
    managed = writer(LEAVE, clock=clock)
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="u1-1"), {"member": "U1", "last_day": "2026-12-18"})
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="u2-1"), {"member": "U2", "last_day": "2027-01-08"})

    clock.now += timedelta(days=5)
    result = await managed.export(["team-a"])

    assert [file.path for file in result.data or ()] == ["example/leave/team-a/u2-1.yaml"]
    assert yaml.safe_load((result.data or ())[0].text)["last_day"] == "2027-01-08"


class Hook(BaseModel):
    """A named endpoint with a token that must never leave the store."""

    name: str
    token: str


HOOKS: ManagedKind[Hook] = ManagedKind(
    owner="example",
    name="hooks",
    entity="hook",
    model=Hook,
    schema_version=1,
    permission="example.hooks.manage",
    retention=KeepVersions(2),
    non_public=frozenset({"token"}),
)


async def test_non_public_fields_are_never_exported() -> None:
    """A field the kind names non-public is left out of the file; the rest of the item is exported."""
    managed = writer(HOOKS, grants=((ADMIN, "example.hooks.manage"),))
    await managed.write(AS_ADMIN, ItemKey(scope="team-a", item_id="deploy"), {"name": "Deploy", "token": "s3cr3t"})

    [file] = (await managed.export(["team-a"])).data or ()

    assert "s3cr3t" not in file.text and "token" not in file.text
    assert yaml.safe_load(file.text)["name"] == "Deploy"
