"""SQS adapters of the queue contract: the work queue and its dead-letter redrive.

Queue URLs are resolved by name on first use, never at boot (decisions/health-checks.md). SDK
failures are classified with ``classify_aws_error``; an SQS error code it does not know is a
permanent error carrying that code.
"""

from typing import TYPE_CHECKING, Any, Final, override

from botocore.exceptions import BotoCoreError, ClientError

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.queue import (
    DeadLetterRedrive,
    QueueMessage,
    QueueService,
    ReceivedMessage,
    RedriveStarted,
    check_delay,
    check_receive,
    check_visibility,
    encode_message,
)
from integrations.aws.client import classify_aws_error

if TYPE_CHECKING:
    from types_boto3_sqs.client import SQSClient

_RECEIVE_COUNT: Final = "ApproximateReceiveCount"


def _failure[T](exc: ClientError | BotoCoreError) -> OperationResult[T]:
    try:
        status, error_code, retry_after = classify_aws_error(exc)
    except ClientError as unknown:
        code = unknown.response.get("Error", {}).get("Code")
        return OperationResult.error(OperationStatus.PERMANENT_ERROR, str(unknown), code)
    return OperationResult.error(status, str(exc), error_code, retry_after)


class _QueueUrls:
    def __init__(self, client: SQSClient) -> None:
        self._client = client
        self._urls: dict[str, str] = {}

    def url(self, name: str) -> str:
        if name not in self._urls:
            self._urls[name] = self._client.get_queue_url(QueueName=name)["QueueUrl"]
        return self._urls[name]


class SqsQueueService(QueueService):
    """The work queue on SQS Standard."""

    def __init__(self, client: SQSClient, *, queue_name: str) -> None:
        self._client = client
        self._queue_name = queue_name
        self._urls = _QueueUrls(client)

    @override
    def send(self, message: QueueMessage, *, delay_seconds: int = 0) -> OperationResult[None]:
        check_delay(delay_seconds)
        try:
            self._client.send_message(
                QueueUrl=self._urls.url(self._queue_name),
                MessageBody=encode_message(message),
                DelaySeconds=delay_seconds,
            )
        except (ClientError, BotoCoreError) as exc:
            return _failure(exc)
        return OperationResult.success()

    @override
    def receive(self, *, max_messages: int, wait_seconds: int) -> OperationResult[tuple[ReceivedMessage, ...]]:
        check_receive(max_messages, wait_seconds)
        try:
            response = self._client.receive_message(
                QueueUrl=self._urls.url(self._queue_name),
                MaxNumberOfMessages=max_messages,
                WaitTimeSeconds=wait_seconds,
                MessageSystemAttributeNames=[_RECEIVE_COUNT],
            )
        except (ClientError, BotoCoreError) as exc:
            return _failure(exc)
        received = tuple(
            ReceivedMessage(
                body=message["Body"],
                receipt=message["ReceiptHandle"],
                receive_count=int(message.get("Attributes", {}).get(_RECEIVE_COUNT, "1")),
            )
            for message in response.get("Messages", [])
        )
        return OperationResult.success(data=received)

    @override
    def delete(self, receipt: str) -> OperationResult[None]:
        try:
            self._client.delete_message(QueueUrl=self._urls.url(self._queue_name), ReceiptHandle=receipt)
        except (ClientError, BotoCoreError) as exc:
            return _failure(exc)
        return OperationResult.success()

    @override
    def change_visibility(self, receipt: str, seconds: int) -> OperationResult[None]:
        check_visibility(seconds)
        try:
            self._client.change_message_visibility(
                QueueUrl=self._urls.url(self._queue_name), ReceiptHandle=receipt, VisibilityTimeout=seconds
            )
        except (ClientError, BotoCoreError) as exc:
            return _failure(exc)
        return OperationResult.success()


class SqsDeadLetterRedrive(DeadLetterRedrive):
    """StartMessageMoveTask from the dead-letter queue back to its source queue."""

    def __init__(self, client: SQSClient, *, dead_letter_queue_name: str) -> None:
        self._client = client
        self._dead_letter_queue_name = dead_letter_queue_name
        self._urls = _QueueUrls(client)

    @override
    def start(self) -> OperationResult[RedriveStarted]:
        try:
            source_arn = self._arn()
            tasks: Any = self._client.list_message_move_tasks(SourceArn=source_arn, MaxResults=1)
            if any(task.get("Status") == "RUNNING" for task in tasks.get("Results", [])):
                return OperationResult.error(
                    OperationStatus.PERMANENT_ERROR, "a redrive is already running", ErrorCode.INVALID_STATE
                )
            started = self._client.start_message_move_task(SourceArn=source_arn)
        except (ClientError, BotoCoreError) as exc:
            return _failure(exc)
        return OperationResult.success(data=RedriveStarted(task_handle=started["TaskHandle"]))

    def _arn(self) -> str:
        attributes = self._client.get_queue_attributes(
            QueueUrl=self._urls.url(self._dead_letter_queue_name), AttributeNames=["QueueArn"]
        )
        return str(attributes["Attributes"]["QueueArn"])
