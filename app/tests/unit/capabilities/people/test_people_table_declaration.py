"""Behavior tests for how terraform/dynamodb.tf provisions the people table.

People, identities, accounts and links share one table keyed by two string
attributes, ``pk`` and ``sk``: a person's items under the person's partition, each
identity or account claim under its tenant's partition. Its one secondary index,
``by_email_key``, holds only keys (identity claims carry email_key, personal data, so the
index copies nothing else); there is no expiry and no stream; it is on-demand under the
two ceiling variables on the table and the index, protected, recoverable for 35 days,
backed up, and reached by the task role through the shared table list and one index grant. The test reads the terraform files as text, as the
other tables' declaration tests do, so an edit that drops a setting fails here. The name, key and
indexes come from the store's own table declaration at the configured default name, so the
declaration and terraform cannot drift apart (decisions/cloud-portability.md).
"""

import re
from pathlib import Path

import pytest

from capabilities.people.settings import PeopleSettings
from capabilities.people.store.items import people_table

pytestmark = pytest.mark.unit

TERRAFORM_DIR = Path(__file__).resolve().parents[5] / "terraform"
DYNAMODB = TERRAFORM_DIR / "dynamodb.tf"
IAM = TERRAFORM_DIR / "iam.tf"
DECLARED = people_table(PeopleSettings.model_fields["table_name"].default)
RESOURCE = DECLARED.name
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


def test_the_table_is_keyed_by_string_pk_and_sk_under_its_name() -> None:
    """The store's declaration names the table and its pk and sk keys; pk, sk and email_key are the declared string attributes."""
    resource = _resource()
    partition, sort = DECLARED.key.partition, DECLARED.key.sort

    assert (partition, sort) == ("pk", "sk")
    assert re.search(rf'^  name\s*=\s*"{DECLARED.name}"$', resource, re.MULTILINE)
    assert re.search(rf'^  hash_key\s*=\s*"{partition}"$', resource, re.MULTILINE)
    assert re.search(rf'^  range_key\s*=\s*"{sort}"$', resource, re.MULTILINE)
    assert _attributes(resource) == {partition: "S", sort: "S", "email_key": "S"}


def test_the_one_index_is_the_keys_only_email_key_lookup() -> None:
    """by_email_key is hashed on email_key, projects keys only and has its own ceilings, as the declaration says."""
    resource = _resource()
    blocks = re.findall(r"^  global_secondary_index \{\n(.*?)^  \}", resource, re.DOTALL | re.MULTILINE)

    assert set(DECLARED.indexes) == {"by_email_key"}
    index = DECLARED.indexes["by_email_key"]
    assert (index.physical_name, index.key.partition, index.key.sort, index.keys_only) == (
        "by_email_key",
        "email_key",
        None,
        True,
    )
    (block,) = blocks
    assert re.search(r'^    name\s*=\s*"by_email_key"$', block, re.MULTILINE)
    assert re.search(r'^    projection_type\s*=\s*"KEYS_ONLY"$', block, re.MULTILINE)
    assert re.findall(r'attribute_name\s*=\s*"([^"]+)"\s*key_type\s*=\s*"([^"]+)"', block) == [("email_key", "HASH")]
    assert len(CEILING.findall(block)) == 1


def test_the_table_has_no_local_index_expiry_or_stream() -> None:
    """Retention is a job rather than expiry, and nothing consumes a stream."""
    resource = _resource()

    assert "local_secondary_index" not in resource
    assert not re.search(r"^  ttl \{", resource, re.MULTILINE)
    assert "stream_enabled" not in resource


def test_the_table_is_on_demand_under_the_ceilings_with_no_fixed_capacity() -> None:
    """PAY_PER_REQUEST with the two ceiling variables, and no provisioned read or write capacity."""
    resource = _resource()

    assert re.search(r'^  billing_mode\s*=\s*"PAY_PER_REQUEST"$', resource, re.MULTILINE)
    assert len(CEILING.findall(resource)) == 2
    assert not re.search(r"\b(read|write)_capacity\b", resource)


def test_the_table_is_protected_and_recoverable_for_35_days() -> None:
    """Deletion protection is on and point-in-time recovery keeps AWS's maximum, 35 days, as people are kept."""
    resource = _resource()

    assert re.search(r"^  deletion_protection_enabled\s*=\s*true$", resource, re.MULTILINE)
    assert re.search(
        r"^  point_in_time_recovery \{\s*enabled\s*=\s*true\s*recovery_period_in_days\s*=\s*35\s*\}", resource, re.MULTILINE
    )


def test_the_table_is_backed_up_and_reachable_through_the_table_list() -> None:
    """The ARN is in the shared table list, which feeds the backups and the task role, is not excluded from backups, and its indexes are granted for Query."""
    text = _text()
    tables = re.search(r"dynamodb_table_arns = \[(.*?)\]", text, re.DOTALL)
    excluded = re.search(r"dynamodb_backup_excluded_arns = \[(.*?)\]", text, re.DOTALL)
    assert tables is not None and excluded is not None
    reference = f"aws_dynamodb_table.{RESOURCE}.arn"

    assert reference in tables.group(1)
    assert reference not in excluded.group(1)
    assert f'"${{{reference}}}/index/*"' in IAM.read_text(encoding="utf-8")
