"""Behavior tests for how terraform provisions the work queue, its DLQ and their alarms.

The work queue is one SQS Standard queue with a Standard dead-letter queue: messages
are at-least-once and possibly out of order, so no FIFO queue is declared, and the
legacy FIFO pair and its unused role are gone. Both queues use SQS-managed
encryption. A message moves to the DLQ after the configured number of receives, and
the DLQ keeps messages longer than the work queue, since a Standard DLQ counts from
the original enqueue time; only the work queue may redrive into it. Two alarms
notify the warning topic: any message in the DLQ, and a work-queue message older
than its threshold. The task role may use the work queue and move messages back
from the DLQ, and nothing more. The test reads the terraform files as text.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TERRAFORM_DIR = Path(__file__).resolve().parents[5] / "terraform"
SQS = TERRAFORM_DIR / "sqs.tf"
ALARMS = TERRAFORM_DIR / "alarms.tf"
IAM = TERRAFORM_DIR / "iam.tf"
VARIABLES = TERRAFORM_DIR / "variables.tf"


def _all_terraform() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(TERRAFORM_DIR.glob("*.tf")))


def _block(path: Path, kind: str, name: str) -> str:
    match = re.search(rf'^resource "{kind}" "{name}" \{{\n(.*?)^\}}', path.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)
    assert match is not None, f"{path.name} declares no {kind}.{name}"
    return match.group(1)


def _variable_default(name: str) -> int:
    match = re.search(rf'^variable "{name}" \{{\n(.*?)^\}}', VARIABLES.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)
    assert match is not None, f"variables.tf declares no {name}"
    default = re.search(r"default\s*=\s*(\d+)", match.group(1))
    assert default is not None, f"{name} has no numeric default"
    return int(default.group(1))


def _iam_statement(resource_reference: str) -> str:
    text = IAM.read_text(encoding="utf-8")
    statements: list[str] = re.findall(r"  statement \{\n(.*?)\n  \}", text, re.DOTALL)
    matching = [statement for statement in statements if resource_reference in statement]
    assert len(matching) == 1, f"expected one task-role statement on {resource_reference}, found {len(matching)}"
    return matching[0]


def _actions(statement: str) -> set[str]:
    return set(re.findall(r'"(sqs:[A-Za-z]+)"', statement))


def test_the_work_queue_and_its_dlq_are_standard_encrypted_queues() -> None:
    """sre-bot-work and sre-bot-work-dlq are Standard queues with SQS-managed encryption."""
    for name, queue_name in (("sre_bot_work", "sre-bot-work"), ("sre_bot_work_dlq", "sre-bot-work-dlq")):
        block = _block(SQS, "aws_sqs_queue", name)

        assert re.search(rf'^  name\s*=\s*"{queue_name}"$', block, re.MULTILINE)
        assert "fifo_queue" not in block
        assert re.search(r"^  sqs_managed_sse_enabled\s*=\s*true$", block, re.MULTILINE)


def test_no_fifo_queue_or_legacy_queue_role_is_declared() -> None:
    """The idle legacy FIFO queue, its DLQ and the role no task assumed are deleted."""
    text = _all_terraform()

    assert "fifo_queue" not in text
    assert "sre_bot_fifo_queue" not in text
    assert "sre_bot_dead_letter_queue" not in text
    assert "sre_bot_sqs_access" not in text


def test_a_message_moves_to_the_dlq_after_the_configured_receives() -> None:
    """The work queue's redrive policy names the DLQ and the receive-count variable, whose default is 5."""
    block = _block(SQS, "aws_sqs_queue", "sre_bot_work")

    assert re.search(r"deadLetterTargetArn\s*=\s*aws_sqs_queue\.sre_bot_work_dlq\.arn", block)
    assert re.search(r"maxReceiveCount\s*=\s*var\.work_queue_max_receive_count", block)
    assert _variable_default("work_queue_max_receive_count") == 5


def test_the_dlq_keeps_messages_longer_than_the_work_queue() -> None:
    """Retention comes from variables: 4 days on the work queue, 14 on the DLQ, so a dead message outlives its original enqueue window."""
    work = _block(SQS, "aws_sqs_queue", "sre_bot_work")
    dlq = _block(SQS, "aws_sqs_queue", "sre_bot_work_dlq")

    assert re.search(r"message_retention_seconds\s*=\s*var\.work_queue_retention_seconds", work)
    assert re.search(r"message_retention_seconds\s*=\s*var\.work_queue_dlq_retention_seconds", dlq)
    assert _variable_default("work_queue_retention_seconds") == 4 * 24 * 3600
    assert _variable_default("work_queue_dlq_retention_seconds") == 14 * 24 * 3600


def test_a_dlq_retention_not_above_the_work_queue_retention_fails_the_plan() -> None:
    """A precondition on the DLQ rejects an override that would let dead messages expire before the work queue's own retention."""
    dlq = _block(SQS, "aws_sqs_queue", "sre_bot_work_dlq")

    assert re.search(
        r"precondition \{\s*condition\s*=\s*var\.work_queue_dlq_retention_seconds\s*>\s*var\.work_queue_retention_seconds",
        dlq,
    )


@pytest.mark.parametrize(
    "name",
    [
        "work_queue_max_receive_count",
        "work_queue_visibility_timeout_seconds",
        "work_queue_retention_seconds",
        "work_queue_dlq_retention_seconds",
        "work_queue_oldest_message_alarm_seconds",
    ],
)
def test_each_queue_variable_rejects_a_fraction(name: str) -> None:
    """Every queue variable is a whole number: SQS and the alarm take integers, so a fractional override fails at plan time."""
    match = re.search(rf'^variable "{name}" \{{\n(.*?)^\}}', VARIABLES.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)
    assert match is not None

    assert re.search(rf"floor\(var\.{name}\)\s*==\s*var\.{name}", match.group(1))


def test_the_work_queue_default_visibility_comes_from_a_variable() -> None:
    """The queue's default visibility timeout is a variable defaulting to 120 seconds."""
    block = _block(SQS, "aws_sqs_queue", "sre_bot_work")

    assert re.search(r"visibility_timeout_seconds\s*=\s*var\.work_queue_visibility_timeout_seconds", block)
    assert _variable_default("work_queue_visibility_timeout_seconds") == 120


def test_only_the_work_queue_may_redrive_into_the_dlq() -> None:
    """A separate redrive allow policy on the DLQ names the work queue alone, avoiding a reference cycle between the two queues."""
    block = _block(SQS, "aws_sqs_queue_redrive_allow_policy", "sre_bot_work_dlq")

    assert re.search(r"queue_url\s*=\s*aws_sqs_queue\.sre_bot_work_dlq\.id", block)
    assert re.search(r'redrivePermission\s*=\s*"byQueue"', block)
    assert re.search(r"sourceQueueArns\s*=\s*\[aws_sqs_queue\.sre_bot_work\.arn\]", block)


def test_a_message_in_the_dlq_raises_the_warning_alarm() -> None:
    """The DLQ alarm fires on one visible message over five minutes and notifies the warning topic on alarm and recovery."""
    block = _block(ALARMS, "aws_cloudwatch_metric_alarm", "sre_bot_work_dlq_messages")

    assert re.search(r'namespace\s*=\s*"AWS/SQS"', block)
    assert re.search(r'metric_name\s*=\s*"ApproximateNumberOfMessagesVisible"', block)
    assert re.search(r"QueueName\s*=\s*aws_sqs_queue\.sre_bot_work_dlq\.name", block)
    assert re.search(r'statistic\s*=\s*"Maximum"', block)
    assert re.search(r'comparison_operator\s*=\s*"GreaterThanOrEqualToThreshold"', block)
    assert re.search(r'threshold\s*=\s*"?1"?', block)
    assert re.search(r'period\s*=\s*"?300"?', block)
    assert re.search(r"alarm_actions\s*=\s*\[aws_sns_topic\.cloudwatch_warning\.arn\]", block)
    assert re.search(r"ok_actions\s*=\s*\[aws_sns_topic\.cloudwatch_warning\.arn\]", block)


def test_an_old_work_queue_message_raises_the_warning_alarm() -> None:
    """The age alarm fires when the oldest message stays above the threshold variable (600 s) for five one-minute periods."""
    block = _block(ALARMS, "aws_cloudwatch_metric_alarm", "sre_bot_work_oldest_message")

    assert re.search(r'metric_name\s*=\s*"ApproximateAgeOfOldestMessage"', block)
    assert re.search(r"QueueName\s*=\s*aws_sqs_queue\.sre_bot_work\.name", block)
    assert re.search(r'statistic\s*=\s*"Maximum"', block)
    assert re.search(r'comparison_operator\s*=\s*"GreaterThanThreshold"', block)
    assert re.search(r"threshold\s*=\s*var\.work_queue_oldest_message_alarm_seconds", block)
    assert re.search(r'period\s*=\s*"?60"?', block)
    assert re.search(r'evaluation_periods\s*=\s*"?5"?', block)
    assert re.search(r'datapoints_to_alarm\s*=\s*"?5"?', block)
    assert re.search(r"alarm_actions\s*=\s*\[aws_sns_topic\.cloudwatch_warning\.arn\]", block)
    assert re.search(r"ok_actions\s*=\s*\[aws_sns_topic\.cloudwatch_warning\.arn\]", block)
    assert _variable_default("work_queue_oldest_message_alarm_seconds") == 600


def test_the_task_role_may_use_the_work_queue_and_nothing_else_on_it() -> None:
    """Send, receive, delete, change visibility and read the URL and attributes, on the work queue only."""
    statement = _iam_statement("aws_sqs_queue.sre_bot_work.arn")

    assert "aws_sqs_queue.sre_bot_work_dlq" not in statement
    assert _actions(statement) == {
        "sqs:SendMessage",
        "sqs:ReceiveMessage",
        "sqs:DeleteMessage",
        "sqs:ChangeMessageVisibility",
        "sqs:GetQueueUrl",
        "sqs:GetQueueAttributes",
    }


def test_the_task_role_may_move_messages_back_from_the_dlq() -> None:
    """The DLQ grant is the message-move actions and what a move reads and deletes, and no send."""
    statement = _iam_statement("aws_sqs_queue.sre_bot_work_dlq.arn")

    assert _actions(statement) == {
        "sqs:StartMessageMoveTask",
        "sqs:ListMessageMoveTasks",
        "sqs:CancelMessageMoveTask",
        "sqs:ReceiveMessage",
        "sqs:DeleteMessage",
        "sqs:GetQueueAttributes",
        "sqs:GetQueueUrl",
        "sqs:ListDeadLetterSourceQueues",
    }


def test_the_queue_grants_live_in_their_own_policy_attached_to_the_task_role() -> None:
    """The SQS statements form their own policy document, attached to the task role, so the shared table and secret policy stays under IAM's managed-policy size limit."""
    text = IAM.read_text(encoding="utf-8")
    shared = re.search(r'^data "aws_iam_policy_document" "sre-bot_secrets_manager" \{\n(.*?)^\}', text, re.DOTALL | re.MULTILINE)
    queue = re.search(r'^data "aws_iam_policy_document" "sre_bot_work_queue" \{\n(.*?)^\}', text, re.DOTALL | re.MULTILINE)
    assert shared is not None and queue is not None

    assert "sqs:" not in shared.group(1)
    assert "aws_sqs_queue.sre_bot_work.arn" in queue.group(1)
    assert "aws_sqs_queue.sre_bot_work_dlq.arn" in queue.group(1)
    policy = _block(IAM, "aws_iam_policy", "sre_bot_work_queue")
    assert "data.aws_iam_policy_document.sre_bot_work_queue.json" in policy
    attachment = _block(IAM, "aws_iam_role_policy_attachment", "sre_bot_work_queue")
    assert "aws_iam_role.sre-bot.name" in attachment
    assert "aws_iam_policy.sre_bot_work_queue.arn" in attachment
