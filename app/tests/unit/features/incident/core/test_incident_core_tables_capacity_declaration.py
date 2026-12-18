"""Behavior tests for how terraform/dynamodb.tf provisions the five incident tables.

Each incident table is on-demand under the two ceiling variables, on the table and
on each of its global secondary indexes, keeps no fixed capacity, has deletion
protection and 35 days of point-in-time recovery, and is backed up. The test reads
the terraform file as text, like
the tables' key and index drift tests, so a later edit that drops one of these
settings fails here rather than in review.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TERRAFORM = Path(__file__).resolve().parents[6] / "terraform" / "dynamodb.tf"
INCIDENT_TABLES = {
    "incidents_table": 2,
    "sre_bot_incident_timeline": 0,
    "sre_bot_incident_status_updates": 0,
    "sre_bot_incident_bindings": 1,
    "sre_bot_incident_members": 0,
}
CEILING = re.compile(
    r"on_demand_throughput \{\s*"
    r"max_read_request_units\s*=\s*var\.dynamodb_max_read_request_units\s*"
    r"max_write_request_units\s*=\s*var\.dynamodb_max_write_request_units\s*\}"
)


def _text() -> str:
    return TERRAFORM.read_text(encoding="utf-8")


def _resource(name: str) -> str:
    match = re.search(rf'^resource "aws_dynamodb_table" "{name}" \{{\n(.*?)^\}}', _text(), re.DOTALL | re.MULTILINE)
    assert match is not None, name
    return match.group(1)


def _indexes(resource: str) -> list[str]:
    return re.findall(r"^  global_secondary_index \{\n(.*?)^  \}", resource, re.DOTALL | re.MULTILINE)


def _table_level(resource: str) -> str:
    """The resource without its index blocks."""
    return re.sub(r"^  global_secondary_index \{\n.*?^  \}\n?", "", resource, flags=re.DOTALL | re.MULTILINE)


@pytest.mark.parametrize("name", sorted(INCIDENT_TABLES))
def test_each_incident_table_is_on_demand_under_the_ceiling(name: str) -> None:
    """PAY_PER_REQUEST with the two ceiling variables at table level, and no fixed capacity anywhere in the resource."""
    resource = _resource(name)

    assert re.search(r'^  billing_mode\s*=\s*"PAY_PER_REQUEST"$', resource, re.MULTILINE)
    assert len(CEILING.findall(_table_level(resource))) == 1
    assert not re.search(r"\b(read|write)_capacity\b", resource)


@pytest.mark.parametrize(("name", "count"), sorted(INCIDENT_TABLES.items()))
def test_each_incident_index_has_its_own_ceiling(name: str, count: int) -> None:
    """Every global secondary index carries the same two ceiling variables, as AWS sets an index's maximum apart."""
    indexes = _indexes(_resource(name))

    assert len(indexes) == count
    for index in indexes:
        assert len(CEILING.findall(index)) == 1


@pytest.mark.parametrize("name", sorted(INCIDENT_TABLES))
def test_each_incident_table_is_protected_and_recoverable(name: str) -> None:
    """Deletion protection is on and point-in-time recovery keeps 35 days."""
    resource = _resource(name)

    assert re.search(r"^  deletion_protection_enabled\s*=\s*true$", resource, re.MULTILINE)
    assert re.search(
        r"^  point_in_time_recovery \{\s*enabled\s*=\s*true\s*recovery_period_in_days\s*=\s*35\s*\}", resource, re.MULTILINE
    )


@pytest.mark.parametrize("name", sorted(INCIDENT_TABLES))
def test_each_incident_table_is_backed_up(name: str) -> None:
    """The table's ARN is in the table list and not among the backup exclusions."""
    text = _text()
    tables = re.search(r"dynamodb_table_arns = \[(.*?)\]", text, re.DOTALL)
    excluded = re.search(r"dynamodb_backup_excluded_arns = \[(.*?)\]", text, re.DOTALL)
    assert tables is not None and excluded is not None

    assert f"aws_dynamodb_table.{name}.arn" in tables.group(1)
    assert f"aws_dynamodb_table.{name}.arn" not in excluded.group(1)
