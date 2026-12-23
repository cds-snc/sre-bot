#!/usr/bin/env python3
"""Check content files in Backstage's entity format against Backstage's own published schemas.

A content kind may carry Backstage's envelope (decisions/provisioned-content.md). Boot applies the
kind's own model, which reads only the fields it needs; this command proves that the files are also
valid Backstage entities, so that Backstage can take over as the source. The schemas are vendored in
``bin/backstage_schemas/`` (see its README for the release). It is a development command, separate
from ``bin.check_content_schemas``, because the image holds no JSON Schema library.

A problem names the file, the place and the rule, never the value.

Usage:
    python -m bin.check_backstage_entities [--root PATH ...]

    --root PATH    a content root to check (repeatable; default: content/ and content/examples/)
"""

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import jsonschema_rs
import yaml

from bin.check_content_schemas import DEFAULT_ROOTS, collect_kinds
from contracts.content import ContentKind

SCHEMAS = Path(__file__).resolve().parent / "backstage_schemas"
API_GROUP = "backstage.io/"


def _schema(name: str) -> dict[str, Any]:
    schema: dict[str, Any] = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    return schema


def _validator(entity_kind: str) -> jsonschema_rs.Validator:
    shared = [(name, _schema(name)) for name in ("Entity", "EntityMeta", "common")]
    return jsonschema_rs.validator_for(
        _schema(f"{entity_kind}.v1alpha1"), registry=jsonschema_rs.Registry(shared), mask="the value"
    )


def check_entities(kinds: Iterable[ContentKind[Any, Any]], roots: Sequence[Path]) -> list[str]:
    """Return one line per problem in the files of every kind that carries Backstage's envelope."""
    lines: list[str] = []
    for kind in kinds:
        if kind.header is None or not all(version.startswith(API_GROUP) for version in kind.header.api_versions):
            continue
        validator = _validator(kind.header.kind)
        for root in roots:
            for path in sorted((root / kind.owner / kind.name).rglob("*.yaml")):
                document = yaml.safe_load(path.read_text(encoding="utf-8"))
                lines.extend(
                    f"{root}: {path.relative_to(root)}: {'.'.join(str(part) for part in error.instance_path) or '-'}: {error.message}"
                    for error in validator.iter_errors(document)
                )
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, action="append", dest="roots")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    problems = check_entities(collect_kinds(), args.roots or DEFAULT_ROOTS)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print("backstage entities ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
