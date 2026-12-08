"""Behavior tests for the audit table declaration against terraform/dynamodb.tf.

The store writes through this declaration; its key and expiry attribute must match the deployed
table, which this test reads as text. The table's two existing indexes are not declared: the
store never reads them (decisions/observability.md tolerates them until the table's next task).
"""

import re
from pathlib import Path

import pytest

from capabilities.audit.store import EXPIRY_ATTRIBUTE, audit_table
from contracts.records import KeySchema

pytestmark = pytest.mark.unit

TERRAFORM = Path(__file__).resolve().parents[5] / "terraform" / "dynamodb.tf"


def _audit_resource() -> str:
    text = TERRAFORM.read_text(encoding="utf-8")
    match = re.search(r'resource "aws_dynamodb_table" "sre_bot_audit_trail" \{(.*?)\n\}', text, re.DOTALL)
    assert match is not None
    return match.group(1)


def test_the_key_matches_the_deployed_table() -> None:
    table = audit_table("sre_bot_audit_trail")
    resource = _audit_resource()

    assert table.key == KeySchema(partition="resource_id", sort="timestamp_correlation_id")
    assert re.search(r'hash_key\s*=\s*"resource_id"', resource)
    assert re.search(r'range_key\s*=\s*"timestamp_correlation_id"', resource)


def test_the_expiry_attribute_matches_the_deployed_table() -> None:
    assert re.search(rf'attribute_name\s*=\s*"{EXPIRY_ATTRIBUTE}"\s*\n\s*enabled\s*=\s*true', _audit_resource())


def test_no_index_is_declared() -> None:
    assert dict(audit_table("sre_bot_audit_trail").indexes) == {}
