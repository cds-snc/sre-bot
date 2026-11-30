"""The local DynamoDB script creates the tables that terraform deploys.

The script runs for real under sh, as ``make dev-setup`` runs it, with a stub ``aws``
first on PATH that records every call and answers describe-table from a state
directory. terraform/dynamodb.tf is read as text. Compared: table names, key schemas,
key attribute types, and each index's name, key schema and projection. Capacity,
expiry, recovery and deletion protection are left out: they have no local meaning.
"""

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPT = REPO_ROOT / ".devcontainer" / "dynamodb-create.sh"
TERRAFORM = REPO_ROOT / "terraform" / "dynamodb.tf"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci_code.yml"

# Tables no code uses any more, kept in terraform until they are retired.
NOT_LOCAL = {"aws_access_requests"}  # TODO(TASK-91)

# Records argv as NUL-terminated fields and ends each call with a newline field.
STUB_AWS = """#!/bin/sh
{ for argument in "$@"; do printf '%s\\0' "$argument"; done; printf '\\n\\0'; } >> "$STUB_LOG"
table=""
previous=""
for argument in "$@"; do
  [ "$previous" = "--table-name" ] && table="$argument"
  previous="$argument"
done
case "$2" in
  describe-table)
    if [ -f "$STUB_STATE/$table" ]; then cat "$STUB_STATE/$table"; exit 0; fi
    echo "ResourceNotFoundException" >&2
    exit 254
    ;;
  update-table)
    if [ -f "$STUB_STATE/$table.updated" ]; then mv "$STUB_STATE/$table.updated" "$STUB_STATE/$table"; fi
    ;;
esac
"""

type Keys = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Index:
    keys: Keys
    projection: str


@dataclass(frozen=True)
class Table:
    keys: Keys
    attributes: dict[str, str]
    indexes: dict[str, Index] = field(default_factory=dict)


def _one(pattern: str, text: str) -> str:
    match = re.search(pattern, text, re.MULTILINE)
    assert match is not None, f"{pattern!r} not found in:\n{text}"
    return match.group(1)


def _terraform_tables() -> dict[str, Table]:
    text = TERRAFORM.read_text(encoding="utf-8")
    tables: dict[str, Table] = {}
    for body in re.findall(r'^resource "aws_dynamodb_table" "\w+" \{\n(.*?)^\}', text, re.DOTALL | re.MULTILINE):
        keys: Keys = ((_one(r'^  hash_key\s*=\s*"([^"]+)"', body), "HASH"),)
        if re.search(r"^  range_key\s*=", body, re.MULTILINE):
            keys += ((_one(r'^  range_key\s*=\s*"([^"]+)"', body), "RANGE"),)
        indexes = {}
        for block in re.findall(r"^  global_secondary_index \{\n(.*?)^  \}", body, re.DOTALL | re.MULTILINE):
            index_keys = tuple(re.findall(r'attribute_name\s*=\s*"([^"]+)"\s*key_type\s*=\s*"([^"]+)"', block))
            assert index_keys, f"no key_schema read from:\n{block}"
            indexes[_one(r'^    name\s*=\s*"([^"]+)"', block)] = Index(
                index_keys, _one(r'^    projection_type\s*=\s*"([^"]+)"', block)
            )
        attributes = dict(re.findall(r'^  attribute \{\s*name\s*=\s*"([^"]+)"\s*type\s*=\s*"([^"]+)"', body, re.MULTILINE))
        tables[_one(r'^  name\s*=\s*"([^"]+)"', body)] = Table(keys, attributes, indexes)
    assert len(tables) == len(re.findall(r'resource\s+"aws_dynamodb_table"', text))
    assert sum(len(t.indexes) for t in tables.values()) == len(re.findall(r"global_secondary_index\s*\{", text))
    return tables


DEPLOYED = _terraform_tables()
LOCAL = {name: table for name, table in DEPLOYED.items() if name not in NOT_LOCAL}
INDEXES = [(name, index) for name, table in LOCAL.items() for index in table.indexes]


@dataclass(frozen=True)
class Call:
    operation: str
    options: dict[str, list[str]]

    @property
    def table(self) -> str:
        return self.options["table-name"][0]

    def shorthand(self, option: str) -> list[dict[str, str]]:
        """Parse Key=Value,Key=Value arguments."""
        return [dict(part.split("=", 1) for part in argument.split(",")) for argument in self.options[option]]


def _index(definition: dict) -> tuple[str, Index]:
    keys = tuple((key["AttributeName"], key["KeyType"]) for key in definition["KeySchema"])
    return definition["IndexName"], Index(keys, definition["Projection"]["ProjectionType"])


def _created(call: Call) -> Table:
    definitions = json.loads(call.options.get("global-secondary-indexes", ["[]"])[0])
    return Table(
        keys=tuple((key["AttributeName"], key["KeyType"]) for key in call.shorthand("key-schema")),
        attributes={item["AttributeName"]: item["AttributeType"] for item in call.shorthand("attribute-definitions")},
        indexes=dict(_index(definition) for definition in definitions),
    )


def _description(table: Table, *, without: str | None = None) -> str:
    """Render a describe-table answer, optionally lacking one index."""
    indexes = [
        {"IndexName": name, "IndexStatus": "ACTIVE", "Projection": {"ProjectionType": index.projection}}
        for name, index in table.indexes.items()
        if name != without
    ]
    return json.dumps({"Table": {"TableStatus": "ACTIVE", "GlobalSecondaryIndexes": indexes}})


@dataclass(frozen=True)
class Sandbox:
    root: Path

    @property
    def state(self) -> Path:
        return self.root / "state"

    def seed(self, tables: dict[str, Table]) -> None:
        for name, table in tables.items():
            (self.state / name).write_text(_description(table), encoding="utf-8")

    def run(self) -> list[Call]:
        """Run the script and return the calls that change a table."""
        log = self.root / "log"
        sh = shutil.which("sh")
        assert sh is not None
        result = subprocess.run(  # noqa: S603 - fixed argv, stubbed PATH
            [sh, str(SCRIPT)],
            env={
                "PATH": f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}",
                "STUB_LOG": str(log),
                "STUB_STATE": str(self.state),
            },
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        calls = []
        for record in log.read_text(encoding="utf-8").split("\n\0"):
            arguments = record.split("\0")[:-1]
            if not arguments:
                continue
            options: dict[str, list[str]] = {}
            for argument in arguments[2:]:
                if argument.startswith("--"):
                    current = options.setdefault(argument.removeprefix("--"), [])
                else:
                    current.append(argument)
            calls.append(Call(arguments[1], options))
        assert calls
        return [call for call in calls if call.operation not in {"describe-table", "list-tables"}]


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    (tmp_path / "state").mkdir()
    (tmp_path / "bin").mkdir()
    stub = tmp_path / "bin" / "aws"
    stub.write_text(STUB_AWS, encoding="utf-8")
    stub.chmod(0o755)
    return Sandbox(tmp_path)


def test_an_empty_volume_gets_every_deployed_table_with_its_keys_and_indexes(sandbox: Sandbox) -> None:
    """Equality covers both directions: nothing missing, nothing that terraform lacks."""
    calls = sandbox.run()

    assert {call.operation for call in calls} == {"create-table"}
    assert len(calls) == len({call.table for call in calls})
    assert {call.table: _created(call) for call in calls} == LOCAL


def test_a_complete_volume_is_left_alone(sandbox: Sandbox) -> None:
    """Every table and index exists, so the script only reads."""
    sandbox.seed(LOCAL)

    assert sandbox.run() == []


@pytest.mark.parametrize(("table", "index"), INDEXES)
def test_an_existing_table_gets_the_one_index_it_lacks(sandbox: Sandbox, table: str, index: str) -> None:
    """Codespaces are not rebuilt, so a new index must reach tables created before it.

    The stub reports the index ACTIVE after the update, so the script's wait ends at once.
    """
    sandbox.seed(LOCAL)
    (sandbox.state / table).write_text(_description(LOCAL[table], without=index), encoding="utf-8")
    (sandbox.state / f"{table}.updated").write_text(_description(LOCAL[table]), encoding="utf-8")

    calls = sandbox.run()

    assert [(call.operation, call.table) for call in calls] == [("update-table", table)]
    (update,) = json.loads(calls[0].options["global-secondary-index-updates"][0])
    expected = LOCAL[table].indexes[index]
    assert _index(update["Create"]) == (index, expected)
    types = {item["AttributeName"]: item["AttributeType"] for item in calls[0].shorthand("attribute-definitions")}
    assert types == {name: LOCAL[table].attributes[name] for name, _ in expected.keys}


def test_each_table_left_out_is_still_deployed() -> None:
    """Removing a table from terraform also removes its exclusion here."""
    assert set(DEPLOYED) >= NOT_LOCAL


@pytest.mark.parametrize("path", ["terraform/**", ".devcontainer/**"])
def test_a_pull_request_that_changes_only_one_side_runs_these_tests(path: str) -> None:
    """Table changes usually touch no app file, so the workflow names both sides."""
    triggers = CI_WORKFLOW.read_text(encoding="utf-8").partition("\njobs:")[0]

    assert re.search(rf'^      - "?{re.escape(path)}"?$', triggers, re.MULTILINE)
