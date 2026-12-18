"""Behavior tests for where terraform grants the task role its DynamoDB access.

Every DynamoDB statement of the task role lives in its own policy document, attached to the
task role, so the shared policy stays under IAM's 6,144-character limit for a managed policy. The table statement covers every table of ``local.dynamodb_table_arns`` and the
index statement the tables that have indexes. The shared policy's update waits for the new
attachment, so one apply that moves the statements never leaves the task without table access.
The test reads terraform/iam.tf as text.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

IAM = Path(__file__).resolve().parents[5] / "terraform" / "iam.tf"


def _text() -> str:
    return IAM.read_text(encoding="utf-8")


def _block(kind: str, name: str) -> str:
    match = re.search(rf'^(?:resource|data) "{kind}" "{name}" \{{\n(.*?)^\}}', _text(), re.DOTALL | re.MULTILINE)
    assert match is not None, f"iam.tf declares no {kind}.{name}"
    return match.group(1)


def test_the_shared_policy_holds_no_dynamodb_statement() -> None:
    """No dynamodb action or table reference is in the shared policy."""
    shared = _block("aws_iam_policy_document", "sre-bot_secrets_manager")

    assert "dynamodb:" not in shared
    assert "aws_dynamodb_table" not in shared
    assert "dynamodb_table_arns" not in shared


def test_the_dynamodb_policy_covers_every_table_and_the_indexed_ones() -> None:
    """The table statement names the table list; the index statement names each table that has indexes."""
    document = _block("aws_iam_policy_document", "sre_bot_dynamodb")

    assert "resources = local.dynamodb_table_arns" in document
    for table in (
        "incidents_table",
        "sre_bot_incident_bindings",
        "sre_bot_audit_trail",
        "webhooks_table",
        "sre_bot_webhook_inbox",
        "sre_bot_outbox",
    ):
        assert f'"${{aws_dynamodb_table.{table}.arn}}/index/*"' in document


def test_the_dynamodb_policy_is_attached_to_the_task_role() -> None:
    """The policy renders the document and is attached to the task role."""
    policy = _block("aws_iam_policy", "sre_bot_dynamodb")
    attachment = _block("aws_iam_role_policy_attachment", "sre_bot_dynamodb")

    assert 'name     = "sre-botDynamoDB"' in policy
    assert "data.aws_iam_policy_document.sre_bot_dynamodb.json" in policy
    assert "aws_iam_role.sre-bot.name" in attachment
    assert "aws_iam_policy.sre_bot_dynamodb.arn" in attachment


def test_the_shared_policy_update_waits_for_the_dynamodb_attachment() -> None:
    """Terraform attaches the new policy before it removes the statements from the shared one."""
    shared = _block("aws_iam_policy", "sre-bot_secrets_manager")

    assert re.search(r"depends_on\s*=\s*\[aws_iam_role_policy_attachment\.sre_bot_dynamodb\]", shared)
