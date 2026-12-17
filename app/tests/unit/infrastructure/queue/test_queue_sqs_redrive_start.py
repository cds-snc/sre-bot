"""The SQS dead-letter redrive: StartMessageMoveTask from the DLQ, refused while a move runs.

moto has no message-move API, so a real boto3 SQS client is driven through botocore's Stubber:
each case lists the calls SQS would receive, in order, with their parameters, and the stub fails
the test on any other call. The adapter's answer is asserted as the route would read it.
"""

import boto3
import pytest
from botocore.stub import Stubber

from contracts.operations import ErrorCode, OperationStatus
from infrastructure.queue.sqs import SqsDeadLetterRedrive

pytestmark = pytest.mark.unit

_DLQ_URL = "https://sqs.ca-central-1.amazonaws.com/123456789012/sre-bot-work-dlq"
_DLQ_ARN = "arn:aws:sqs:ca-central-1:123456789012:sre-bot-work-dlq"


def _stubbed() -> tuple[SqsDeadLetterRedrive, Stubber]:
    client = boto3.client("sqs", region_name="ca-central-1", aws_access_key_id="x", aws_secret_access_key="x")
    stubber = Stubber(client)
    stubber.add_response("get_queue_url", {"QueueUrl": _DLQ_URL}, {"QueueName": "sre-bot-work-dlq"})
    stubber.add_response(
        "get_queue_attributes",
        {"Attributes": {"QueueArn": _DLQ_ARN}},
        {"QueueUrl": _DLQ_URL, "AttributeNames": ["QueueArn"]},
    )
    return SqsDeadLetterRedrive(client, dead_letter_queue_name="sre-bot-work-dlq"), stubber


def test_a_redrive_starts_a_move_task_from_the_dead_letter_queue_to_its_source():
    redrive, stubber = _stubbed()
    stubber.add_response(
        "list_message_move_tasks", {"Results": [{"Status": "COMPLETED"}]}, {"SourceArn": _DLQ_ARN, "MaxResults": 1}
    )
    stubber.add_response("start_message_move_task", {"TaskHandle": "handle-1"}, {"SourceArn": _DLQ_ARN})

    with stubber:
        result = redrive.start()

    assert result.is_success
    assert result.data is not None and result.data.task_handle == "handle-1"
    stubber.assert_no_pending_responses()


def test_a_redrive_while_a_move_runs_is_refused_with_invalid_state():
    redrive, stubber = _stubbed()
    stubber.add_response(
        "list_message_move_tasks", {"Results": [{"Status": "RUNNING"}]}, {"SourceArn": _DLQ_ARN, "MaxResults": 1}
    )

    with stubber:
        result = redrive.start()

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.INVALID_STATE
    stubber.assert_no_pending_responses()


def test_an_sqs_error_is_returned_as_a_failed_result():
    redrive, stubber = _stubbed()
    stubber.add_client_error("list_message_move_tasks", service_error_code="UnsupportedOperation", http_status_code=400)

    with stubber:
        result = redrive.start()

    assert not result.is_success
    assert result.error_code == "UnsupportedOperation"
