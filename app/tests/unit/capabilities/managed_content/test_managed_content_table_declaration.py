"""Behavior tests for how terraform/dynamodb.tf provisions the two managed-content tables.

Managed kinds store their versions in one of two tables, by retention. Kinds kept by version count
use ``sre_bot_managed_content``: 35 days of point-in-time recovery, no item expiry, backed up.
Kinds with a time-based expiry (declared time off, rotation overrides) use
``sre_bot_managed_content_expiring``: items expire through ``expires_at``, point-in-time recovery
keeps 7 days, and the table is left out of the 30-day backups, so no recovery copy keeps an expired
item longer than that window. Both are keyed by an item key and a version key, so a write creates
the next version only if it is absent and the latest version is a descending read, and both are
on-demand under the two ceiling variables with deletion protection. The test reads the terraform
file as text, like the other table declaration tests, so a later edit that drops one of these
settings fails here rather than in review.
"""

import re
from pathlib import Path

import pytest

from capabilities.managed_content.store import EXPIRY_ATTRIBUTE, managed_content_table

pytestmark = pytest.mark.unit

TERRAFORM = Path(__file__).resolve().parents[5] / "terraform" / "dynamodb.tf"
VERSIONED = "sre_bot_managed_content"
EXPIRING = "sre_bot_managed_content_expiring"
CEILING = re.compile(
    r"on_demand_throughput \{\s*"
    r"max_read_request_units\s*=\s*var\.dynamodb_max_read_request_units\s*"
    r"max_write_request_units\s*=\s*var\.dynamodb_max_write_request_units\s*\}"
)
TTL = re.compile(r'^  ttl \{\s*attribute_name\s*=\s*"expires_at"\s*enabled\s*=\s*true\s*\}', re.MULTILINE)


def _text() -> str:
    return TERRAFORM.read_text(encoding="utf-8")


def _resource(table: str) -> str:
    match = re.search(rf'^resource "aws_dynamodb_table" "{table}" \{{\n(.*?)^\}}', _text(), re.DOTALL | re.MULTILINE)
    assert match is not None, table
    return match.group(1)


def _recovery_days(resource: str) -> int | None:
    match = re.search(
        r"^  point_in_time_recovery \{\s*enabled\s*=\s*true\s*recovery_period_in_days\s*=\s*(\d+)\s*\}", resource, re.MULTILINE
    )
    return None if match is None else int(match.group(1))


def _list(name: str) -> str:
    match = re.search(rf"{name} = \[(.*?)\]", _text(), re.DOTALL)
    assert match is not None, name
    return match.group(1)


@pytest.mark.parametrize("table", [VERSIONED, EXPIRING])
def test_table_is_named_and_keyed_by_item_and_version(table: str) -> None:
    """The item key is the hash key and the version key the range key, both strings, with no index."""
    resource = _resource(table)

    assert re.search(rf'^  name\s*=\s*"{table}"$', resource, re.MULTILINE)
    assert re.search(r'^  hash_key\s*=\s*"item_key"$', resource, re.MULTILINE)
    assert re.search(r'^  range_key\s*=\s*"version_key"$', resource, re.MULTILINE)
    for name in ("item_key", "version_key"):
        assert re.search(rf'attribute \{{\s*name\s*=\s*"{name}"\s*type\s*=\s*"S"\s*\}}', resource)
    assert "global_secondary_index" not in resource


@pytest.mark.parametrize("table", [VERSIONED, EXPIRING])
def test_table_is_on_demand_under_the_ceiling_with_deletion_protection(table: str) -> None:
    """PAY_PER_REQUEST with the two ceiling variables, no fixed capacity, and deletion protection on."""
    resource = _resource(table)

    assert re.search(r'^  billing_mode\s*=\s*"PAY_PER_REQUEST"$', resource, re.MULTILINE)
    assert len(CEILING.findall(resource)) == 1
    assert not re.search(r"\b(read|write)_capacity\b", resource)
    assert re.search(r"^  deletion_protection_enabled\s*=\s*true$", resource, re.MULTILINE)


def test_the_versioned_table_keeps_35_days_of_recovery_expires_nothing_and_is_backed_up() -> None:
    """Kinds kept by version count: full recovery and backups, and no item TTL."""
    resource = _resource(VERSIONED)

    assert _recovery_days(resource) == 35
    assert "ttl {" not in resource
    assert f"aws_dynamodb_table.{VERSIONED}.arn" in _list("dynamodb_table_arns")
    assert f"aws_dynamodb_table.{VERSIONED}.arn" not in _list("dynamodb_backup_excluded_arns")


def test_the_expiring_table_expires_items_keeps_7_days_of_recovery_and_is_not_backed_up() -> None:
    """Kinds with a time-based expiry: expires_at drives the TTL, recovery keeps 7 days, and no 30-day backup holds them."""
    resource = _resource(EXPIRING)

    assert TTL.search(resource)
    assert _recovery_days(resource) == 7
    assert f"aws_dynamodb_table.{EXPIRING}.arn" in _list("dynamodb_table_arns")
    assert f"aws_dynamodb_table.{EXPIRING}.arn" in _list("dynamodb_backup_excluded_arns")


@pytest.mark.parametrize("table", [VERSIONED, EXPIRING])
def test_the_store_declares_the_same_key_as_the_deployed_table(table: str) -> None:
    """The version store's RecordTable names the hash and range keys terraform provisions, with no index."""
    declared = managed_content_table(table)
    resource = _resource(table)

    assert re.search(rf'^  hash_key\s*=\s*"{declared.key.partition}"$', resource, re.MULTILINE)
    assert re.search(rf'^  range_key\s*=\s*"{declared.key.sort}"$', resource, re.MULTILINE)
    assert dict(declared.indexes) == {}


def test_the_store_writes_its_expiry_to_the_expiring_tables_ttl_attribute() -> None:
    """The attribute the store sets on an expiring kind's versions is the one the TTL reads."""
    assert EXPIRY_ATTRIBUTE == "expires_at"
    assert TTL.search(_resource(EXPIRING))
