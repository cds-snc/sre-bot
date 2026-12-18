"""Behavior tests for the incident members table's keys in terraform/dynamodb.tf.

One item per member of an incident: the partition key is the incident id and the sort key the
person id, both strings under the generic PK and SK names the other incident tables use, so a
membership check is one read and the roster one query. The table has no index and no expiry: a
member is kept with its incident. The capacity, protection and backup settings are covered with
the other incident tables. The test reads the terraform file as text.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TERRAFORM = Path(__file__).resolve().parents[6] / "terraform" / "dynamodb.tf"
NAME = "sre_bot_incident_members"


def _resource() -> str:
    match = re.search(
        rf'^resource "aws_dynamodb_table" "{NAME}" \{{\n(.*?)^\}}',
        TERRAFORM.read_text(encoding="utf-8"),
        re.DOTALL | re.MULTILINE,
    )
    assert match is not None, NAME
    return match.group(1)


def test_the_members_table_is_keyed_by_incident_then_person() -> None:
    """Named sre_bot_incident_members, hash key PK and range key SK, each declared as a string and nothing else declared."""
    resource = _resource()

    assert re.search(rf'^  name\s*=\s*"{NAME}"$', resource, re.MULTILINE)
    assert re.search(r'^  hash_key\s*=\s*"PK"$', resource, re.MULTILINE)
    assert re.search(r'^  range_key\s*=\s*"SK"$', resource, re.MULTILINE)
    attributes = re.findall(r'attribute \{\s*name\s*=\s*"(\w+)"\s*type\s*=\s*"(\w)"\s*\}', resource)
    assert sorted(attributes) == [("PK", "S"), ("SK", "S")]


def test_the_members_table_has_no_index_and_no_expiry() -> None:
    """No global secondary index and no TTL: an index waits for a reader by person, and members never expire."""
    resource = _resource()

    assert "global_secondary_index" not in resource
    assert "ttl" not in resource
