"""The Backstage entity check: files of a Backstage kind pass Backstage's own published schemas.

Files are real files under a temporary root; the schemas are the vendored ones.
"""

from pathlib import Path
from typing import Any

import pytest

from bin.check_backstage_entities import check_entities
from bin.check_content_schemas import DEFAULT_ROOTS, collect_kinds
from capabilities.product_catalog.schemas import COMPONENTS, SYSTEMS
from tests.factories.content import PARTS, WIDGETS, part_text, widget_text, write_item
from tests.unit.capabilities.product_catalog.product_files import product_document, write_product

pytestmark = pytest.mark.unit

SECRET = "s3cr3t-value-never-logged"


@pytest.mark.parametrize("kind", ["Component", "System"])
def test_a_valid_entity_passes(tmp_path: Path, kind: str) -> None:
    write_product(tmp_path, product_document(kind=kind))

    assert check_entities([COMPONENTS, SYSTEMS], [tmp_path]) == []


def _without_lifecycle(document: dict[str, Any]) -> None:
    del document["spec"]["lifecycle"]


def _numeric_annotation(document: dict[str, Any]) -> None:
    document["metadata"]["annotations"]["example.com/count"] = 3


def _unknown_top_level(document: dict[str, Any]) -> None:
    document["extra"] = SECRET


def _null_description(document: dict[str, Any]) -> None:
    document["metadata"]["description"] = [SECRET]


@pytest.mark.parametrize("spoil", [_without_lifecycle, _numeric_annotation, _unknown_top_level, _null_description])
def test_an_entity_backstage_would_refuse_is_reported_without_its_value(tmp_path: Path, spoil: Any) -> None:
    """Each case is a file the bot's own model accepts, so only Backstage's schema catches it."""
    document = product_document()
    spoil(document)
    write_product(tmp_path, document)

    (line,) = check_entities([COMPONENTS], [tmp_path])

    assert "product-catalog/components/example-website.yaml" in line
    assert SECRET not in line


def test_kinds_of_another_header_are_left_alone(tmp_path: Path) -> None:
    write_item(tmp_path, WIDGETS, "first.yaml", widget_text("first"))
    write_item(tmp_path, PARTS, "bolt.yaml", part_text("bolt"))

    assert check_entities([WIDGETS, PARTS], [tmp_path]) == []


def test_the_shipped_content_passes_and_holds_an_example_of_each_product_kind() -> None:
    assert check_entities(collect_kinds(), DEFAULT_ROOTS) == []
    for kind in (COMPONENTS, SYSTEMS):
        assert list((DEFAULT_ROOTS[1] / kind.owner / kind.name).glob("*.yaml"))
