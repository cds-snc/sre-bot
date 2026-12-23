"""Builders of product files as YAML-ready mappings, and a loader over a temporary content root."""

from pathlib import Path
from typing import Any

import yaml

from capabilities.product_catalog import plugin
from contracts.content import ContentCatalogue, ContentLoadError, ContentProblem
from infrastructure.content.loader import ContentLoader

ON_CALL = "opsgenie:11111111-2222-3333-4444-555555555555"


def product_document(name: str = "example-website", *, kind: str = "Component", **annotations: str | None) -> dict[str, Any]:
    """A valid product file; an annotation keyword (``on_call``) replaces the default, ``None`` removes it."""
    fields: dict[str, str | None] = {"title_en_US": "Example", "title_fr_FR": "Exemple", "on_call": ON_CALL, **annotations}
    spec: dict[str, Any] = {"owner": "group:example-org/example-team"}
    if kind == "Component":
        spec |= {"type": "website", "lifecycle": "production"}
    return {
        "apiVersion": "backstage.io/v1alpha1",
        "kind": kind,
        "metadata": {
            "name": name,
            "annotations": {f"sre-bot/{key.replace('_', '-')}": value for key, value in fields.items() if value is not None},
        },
        "spec": spec,
    }


def write_product(root: Path, document: dict[str, Any], *, folder: str = "") -> None:
    """Write a product file where its kind and name put it, in ``folder`` under the kind when given."""
    directory = root / "product-catalog" / f"{document['kind'].lower()}s" / folder
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{document['metadata']['name']}.yaml").write_text(
        yaml.safe_dump(document, allow_unicode=True), encoding="utf-8"
    )


def load_products(root: Path) -> ContentCatalogue:
    """Load the root through the kinds the plugin registers, as boot does."""
    loader = ContentLoader(root, max_file_bytes=16_384, max_items_per_kind=200)
    plugin.register_content_kinds(loader)
    return loader.load()


def only_problem(root: Path, document: dict[str, Any]) -> ContentProblem:
    """Write one file and return the one problem loading it raises."""
    write_product(root, document)
    try:
        load_products(root)
    except ContentLoadError as error:
        (problem,) = error.problems
        return problem
    raise AssertionError("the file loaded")
