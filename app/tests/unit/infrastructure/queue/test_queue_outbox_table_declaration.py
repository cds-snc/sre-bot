"""Behavior tests for how terraform/dynamodb.tf provisions the outbox table.

The outbox holds one entry per message a producer commits with its state change,
keyed by the producer's deterministic entry id. ``pending`` (one constant value) and
``pending_since`` (epoch milliseconds) are set only while an entry waits to be sent,
so the ``by_pending`` index holds only the entries the relay must send, oldest first.
Sent entries expire through ``expires_at``; the table is on-demand under the two
ceiling variables, protected, recoverable for 7 days, left out of the 30-day
backups as a short-lived log, and its index is granted to the task role. The test
reads the terraform files as text, as the other tables' declaration tests do.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TERRAFORM_DIR = Path(__file__).resolve().parents[5] / "terraform"
DYNAMODB = TERRAFORM_DIR / "dynamodb.tf"
IAM = TERRAFORM_DIR / "iam.tf"
RESOURCE = "sre_bot_outbox"
CEILING = re.compile(
    r"on_demand_throughput \{\s*"
    r"max_read_request_units\s*=\s*var\.dynamodb_max_read_request_units\s*"
    r"max_write_request_units\s*=\s*var\.dynamodb_max_write_request_units\s*\}"
)


def _text() -> str:
    return DYNAMODB.read_text(encoding="utf-8")


def _resource() -> str:
    match = re.search(rf'^resource "aws_dynamodb_table" "{RESOURCE}" \{{\n(.*?)^\}}', _text(), re.DOTALL | re.MULTILINE)
    assert match is not None, f"terraform/dynamodb.tf declares no {RESOURCE} table"
    return match.group(1)


def _attributes(resource: str) -> dict[str, str]:
    pairs = re.findall(r'attribute \{\s*name\s*=\s*"([^"]+)"\s*type\s*=\s*"([^"]+)"\s*\}', resource)
    return dict(pairs)


def test_the_table_is_keyed_by_the_string_entry_id_under_its_name() -> None:
    """The partition key is entry_id, a string, with no sort key; the other attributes are the index keys."""
    resource = _resource()

    assert re.search(r'^  name\s*=\s*"sre_bot_outbox"$', resource, re.MULTILINE)
    assert re.search(r'^  hash_key\s*=\s*"entry_id"$', resource, re.MULTILINE)
    assert not re.search(r"^  range_key", resource, re.MULTILINE)
    assert _attributes(resource) == {"entry_id": "S", "pending": "S", "pending_since": "N"}


def test_the_pending_index_holds_whole_entries_oldest_first_under_the_ceilings() -> None:
    """by_pending is keyed by pending and pending_since, projects every attribute, and carries the ceilings."""
    resource = _resource()
    index = re.search(r"global_secondary_index \{(.*?)\n  \}", resource, re.DOTALL)
    assert index is not None
    body = index.group(1)

    assert resource.count("global_secondary_index {") == 1
    assert re.search(r'name\s*=\s*"by_pending"', body)
    assert re.search(r'projection_type\s*=\s*"ALL"', body)
    assert re.search(r'attribute_name\s*=\s*"pending"\s*key_type\s*=\s*"HASH"', body)
    assert re.search(r'attribute_name\s*=\s*"pending_since"\s*key_type\s*=\s*"RANGE"', body)
    assert len(CEILING.findall(body)) == 1


def test_sent_entries_expire_and_nothing_consumes_a_stream() -> None:
    """Expiry reads expires_at, and the relay polls the index rather than a stream."""
    resource = _resource()

    assert re.search(r'^  ttl \{\s*attribute_name\s*=\s*"expires_at"\s*enabled\s*=\s*true\s*\}', resource, re.MULTILINE)
    assert "stream_enabled" not in resource


def test_the_table_is_on_demand_protected_and_recoverable_for_7_days() -> None:
    """PAY_PER_REQUEST under the ceilings, deletion protection on, point-in-time recovery for the 7-day entry life."""
    resource = _resource()

    assert re.search(r'^  billing_mode\s*=\s*"PAY_PER_REQUEST"$', resource, re.MULTILINE)
    assert len(CEILING.findall(resource)) == 2
    assert not re.search(r"\b(read|write)_capacity\b", resource)
    assert re.search(r"^  deletion_protection_enabled\s*=\s*true$", resource, re.MULTILINE)
    assert re.search(
        r"^  point_in_time_recovery \{\s*enabled\s*=\s*true\s*recovery_period_in_days\s*=\s*7\s*\}", resource, re.MULTILINE
    )


def test_the_table_is_reachable_left_out_of_backups_and_its_index_granted() -> None:
    """The ARN is in the shared table list and the backup exclusions, and the task role may query its index."""
    text = _text()
    tables = re.search(r"dynamodb_table_arns = \[(.*?)\]", text, re.DOTALL)
    excluded = re.search(r"dynamodb_backup_excluded_arns = \[(.*?)\]", text, re.DOTALL)
    assert tables is not None and excluded is not None
    reference = f"aws_dynamodb_table.{RESOURCE}.arn"

    assert reference in tables.group(1)
    assert reference in excluded.group(1)
    assert f'"${{{reference}}}/index/*"' in IAM.read_text(encoding="utf-8")
