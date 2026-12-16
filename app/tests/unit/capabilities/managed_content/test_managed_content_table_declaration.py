"""Behavior tests for how terraform/dynamodb.tf provisions the managed-content table.

Every managed kind stores its versions in one table: an item key as the partition and
a version key as the sort, so a write creates the next version only if it is absent
and the latest version is a descending read. The table is on-demand under the two
ceiling variables with no fixed capacity, has deletion protection and 35 days of
point-in-time recovery, expires items through expires_at, and is backed up. The test
reads the terraform file as text, like the other table declaration tests, so a later
edit that drops one of these settings fails here rather than in review.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TERRAFORM = Path(__file__).resolve().parents[5] / "terraform" / "dynamodb.tf"
TABLE = "sre_bot_managed_content"
CEILING = re.compile(
    r"on_demand_throughput \{\s*"
    r"max_read_request_units\s*=\s*var\.dynamodb_max_read_request_units\s*"
    r"max_write_request_units\s*=\s*var\.dynamodb_max_write_request_units\s*\}"
)


def _text() -> str:
    return TERRAFORM.read_text(encoding="utf-8")


def _resource() -> str:
    match = re.search(rf'^resource "aws_dynamodb_table" "{TABLE}" \{{\n(.*?)^\}}', _text(), re.DOTALL | re.MULTILINE)
    assert match is not None, TABLE
    return match.group(1)


def test_table_is_named_and_keyed_by_item_and_version() -> None:
    """The item key is the hash key and the version key the range key, both strings, with no index."""
    resource = _resource()

    assert re.search(rf'^  name\s*=\s*"{TABLE}"$', resource, re.MULTILINE)
    assert re.search(r'^  hash_key\s*=\s*"item_key"$', resource, re.MULTILINE)
    assert re.search(r'^  range_key\s*=\s*"version_key"$', resource, re.MULTILINE)
    for name in ("item_key", "version_key"):
        assert re.search(rf'attribute \{{\s*name\s*=\s*"{name}"\s*type\s*=\s*"S"\s*\}}', resource)
    assert "global_secondary_index" not in resource


def test_table_is_on_demand_under_the_ceiling() -> None:
    """PAY_PER_REQUEST with the two ceiling variables, and no fixed capacity."""
    resource = _resource()

    assert re.search(r'^  billing_mode\s*=\s*"PAY_PER_REQUEST"$', resource, re.MULTILINE)
    assert len(CEILING.findall(resource)) == 1
    assert not re.search(r"\b(read|write)_capacity\b", resource)


def test_table_is_protected_recoverable_and_expires_items() -> None:
    """Deletion protection is on, point-in-time recovery keeps 35 days, and expires_at drives the item TTL."""
    resource = _resource()

    assert re.search(r"^  deletion_protection_enabled\s*=\s*true$", resource, re.MULTILINE)
    assert re.search(
        r"^  point_in_time_recovery \{\s*enabled\s*=\s*true\s*recovery_period_in_days\s*=\s*35\s*\}", resource, re.MULTILINE
    )
    assert re.search(r'^  ttl \{\s*attribute_name\s*=\s*"expires_at"\s*enabled\s*=\s*true\s*\}', resource, re.MULTILINE)


def test_table_is_reachable_and_backed_up() -> None:
    """The table's ARN is in the table list, which feeds the task role and the backups, and is not excluded."""
    text = _text()
    tables = re.search(r"dynamodb_table_arns = \[(.*?)\]", text, re.DOTALL)
    excluded = re.search(r"dynamodb_backup_excluded_arns = \[(.*?)\]", text, re.DOTALL)
    assert tables is not None and excluded is not None

    assert f"aws_dynamodb_table.{TABLE}.arn" in tables.group(1)
    assert f"aws_dynamodb_table.{TABLE}.arn" not in excluded.group(1)
