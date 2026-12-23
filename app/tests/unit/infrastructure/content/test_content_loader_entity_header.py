"""Loading a kind whose files carry an entity envelope (apiVersion, kind, metadata.name), over real files.

The envelope is checked before the kind's model, as the native header is; every problem names the
file and field and never the value.
"""

from pathlib import Path

import pytest

from contracts.content import ContentKind, ContentLoadError, ContentProblem, EntityHeader
from infrastructure.content.loader import ContentLoader
from tests.factories.content import PARTS, WIDGETS, PartDocument, WidgetDocument, part_text, widget_text, write_item

pytestmark = pytest.mark.unit

SECRET = "s3cr3t-value-never-logged"


def _loader(root: Path, *kinds: ContentKind) -> ContentLoader:
    loader = ContentLoader(root, max_file_bytes=16_384, max_items_per_kind=200)
    for kind in kinds or (PARTS,):
        loader.register(kind)
    return loader


def _only(root: Path) -> ContentProblem:
    with pytest.raises(ContentLoadError) as raised:
        _loader(root).load()
    (problem,) = raised.value.problems
    return problem


@pytest.mark.parametrize("api_version", ["probe.example/v1", "probe.example/v2"])
def test_an_entity_file_loads_under_its_namespace_and_name(tmp_path: Path, api_version: str) -> None:
    write_item(tmp_path, PARTS, "bolt.yaml", part_text("bolt", api_version=api_version))

    assert dict(_loader(tmp_path).load().items(PARTS)) == {"default/bolt": "default"}


def test_an_entity_as_a_catalogue_api_returns_it_loads(tmp_path: Path) -> None:
    """Fields the source adds (relations, status, uid, etag) are accepted and ignored."""
    text = part_text("bolt", extra="  uid: abc\n  etag: def\nrelations: []\nstatus: {}\n")
    write_item(tmp_path, PARTS, "bolt.yaml", text)

    assert list(_loader(tmp_path).load().items(PARTS)) == ["default/bolt"]


@pytest.mark.parametrize(
    ("text", "field"),
    [
        (part_text("bolt", api_version=f"{SECRET}/v1"), "apiVersion"),
        (part_text("bolt", kind=SECRET), "kind"),
        (part_text("nut"), "metadata.name"),
        (part_text("Bolt"), "metadata.name"),
        (part_text("bolt", extra=f"  namespace: {SECRET.upper()}\n"), "metadata.namespace"),
        ("apiVersion: probe.example/v1\nkind: Part\n", "metadata"),
    ],
)
def test_a_wrong_envelope_is_refused_naming_the_field_and_not_the_value(tmp_path: Path, text: str, field: str) -> None:
    write_item(tmp_path, PARTS, "bolt.yaml", text)

    problem = _only(tmp_path)

    assert (problem.file, problem.field) == ("probe/parts/bolt.yaml", field)
    assert SECRET not in problem.message.lower()


def test_one_name_in_two_folders_is_refused_naming_both_files(tmp_path: Path) -> None:
    write_item(tmp_path, PARTS, "a/bolt.yaml", part_text("bolt"))
    write_item(tmp_path, PARTS, "b/bolt.yaml", part_text("bolt"))

    problem = _only(tmp_path)

    assert (problem.file, problem.field) == ("probe/parts/b/bolt.yaml", "metadata.name")
    assert "probe/parts/a/bolt.yaml" in problem.message


def test_one_name_in_two_namespaces_is_two_items(tmp_path: Path) -> None:
    write_item(tmp_path, PARTS, "a/bolt.yaml", part_text("bolt"))
    write_item(tmp_path, PARTS, "b/bolt.yaml", part_text("bolt", extra="  namespace: other\n"))

    assert dict(_loader(tmp_path).load().items(PARTS)) == {"default/bolt": "default", "other/bolt": "other"}


def test_both_headers_load_side_by_side_and_are_not_interchangeable(tmp_path: Path) -> None:
    write_item(tmp_path, PARTS, "bolt.yaml", part_text("bolt"))
    write_item(tmp_path, WIDGETS, "first.yaml", widget_text("first"))
    catalogue = _loader(tmp_path, PARTS, WIDGETS).load()
    assert (list(catalogue.items(PARTS)), list(catalogue.items(WIDGETS))) == (["default/bolt"], ["first"])

    write_item(tmp_path, WIDGETS, "second.yaml", part_text("second"))
    with pytest.raises(ContentLoadError):
        _loader(tmp_path, PARTS, WIDGETS).load()


@pytest.mark.parametrize("name", ["a", "sre-bot", "notify_api", "design.canada.ca", "a--b", "a" * 63])
def test_names_a_catalogue_accepts_are_accepted(tmp_path: Path, name: str) -> None:
    write_item(tmp_path, PARTS, f"{name}.yaml", part_text(name))

    assert list(_loader(tmp_path).load().items(PARTS)) == [f"default/{name}"]


@pytest.mark.parametrize("name", ["-a", "a-", ".a", "a b", "a/b", "a" * 64])
def test_other_names_are_refused(tmp_path: Path, name: str) -> None:
    write_item(tmp_path, PARTS, "bolt.yaml", part_text(name))

    assert _only(tmp_path).field == "metadata.name"


def test_a_header_and_a_model_that_do_not_match_are_refused_at_registration() -> None:
    header = EntityHeader(api_versions=frozenset({"probe.example/v1"}), kind="Part")
    with pytest.raises(ValueError, match="model"):
        ContentKind(owner="probe", name="parts", model=WidgetDocument, build=str, header=header)
    with pytest.raises(ValueError, match="model"):
        ContentKind(owner="probe", name="parts", model=PartDocument, build=str)
