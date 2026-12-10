import requests
from fastapi import HTTPException
from slack_sdk import WebClient
from sns_message_validator import (
    InvalidCertURLException,
    InvalidMessageTypeException,
    InvalidSignatureVersionException,
    SignatureVerificationFailureException,
    SNSMessageValidator,
)
from structlog import get_logger

from capabilities.webhooks.api import (
    SenderVerdict,
    check_sns_sender,
    sns_confirmation_url_allowed,
    sns_fetch_timeout_seconds,
)
from models.webhooks import AwsSnsPayload, WebhookPayload, WebhookResult
from modules.ops.notifications import log_ops_message
from modules.webhooks.aws_sns_notification import process_aws_notification_payload

logger = get_logger()
sns_message_validator = SNSMessageValidator()


def process_aws_sns_payload(payload: AwsSnsPayload, client: WebClient, instance_ref: str | None = None) -> WebhookResult:
    """Process a verified AWS SNS message under the sender-account floor and return what the route does.

    ``instance_ref`` is the instance's non-secret reference (None before the upgrade job gave it one);
    logs and ops messages name the instance by it, never by its URL token.
    TODO(TASK-37.5): deleted with the legacy route; the pipeline's SNS entry point replaces it.
    """
    aws_sns_payload = validate_sns_payload(
        payload,
        client,
    )
    reference = instance_ref or "unreferenced"
    check = check_sns_sender(aws_sns_payload.Type, aws_sns_payload.TopicArn, instance_ref)
    if check.verdict is SenderVerdict.REFUSED:
        if check.first_report:
            log_ops_message(
                f"Refused an AWS SNS {aws_sns_payload.Type} from unlisted account `{check.account}` "
                f"on webhook instance `{reference}`"
            )
        return WebhookResult(status="error", action="none", message="Sender not allowed", refused=True)
    if check.verdict is SenderVerdict.REPORTED and check.first_report:
        log_ops_message(
            f"AWS SNS notifications from unlisted account `{check.account}` reach webhook instance `{reference}`; "
            "they will be refused once the sender floor is enforced"
        )

    webhook_result = WebhookResult(
        status="error",
        action="none",
        payload=None,
        message="Unhandled AWS SNS payload type",
    )
    if aws_sns_payload.Type == "SubscriptionConfirmation":
        return _confirm_subscription(aws_sns_payload, reference)

    if aws_sns_payload.Type == "UnsubscribeConfirmation":
        logger.info("unsubscribed_webhook_from_topic", instance_ref=reference, topic_arn=aws_sns_payload.TopicArn)
        log_ops_message(f"`{aws_sns_payload.TopicArn}` unsubscribed from webhook instance `{reference}`")
        webhook_result = WebhookResult(status="success", action="log", payload=None, sns_subscription="unsubscribed")

    if aws_sns_payload.Type == "Notification":
        blocks = process_aws_notification_payload(aws_sns_payload, client)
        if not blocks:
            logger.info(
                "payload_empty_message",
                payload_type="AwsSnsPayload",
                sns_type=aws_sns_payload.Type,
            )
            return WebhookResult(
                status="error",
                action="none",
                message="Empty AWS SNS Notification message",
            )
        webhook_result = WebhookResult(
            status="success",
            action="post",
            payload=WebhookPayload(blocks=blocks),
        )
    return webhook_result


def _confirm_subscription(aws_sns_payload: AwsSnsPayload, reference: str) -> WebhookResult:
    """Fetch the SubscribeURL of a listed sender: only on an SNS host, without redirects, within the timeout."""
    log = logger.bind(instance_ref=reference, topic_arn=aws_sns_payload.TopicArn)
    if not sns_confirmation_url_allowed(aws_sns_payload.SubscribeURL):
        log.warning("subscription_confirmation_url_refused")
        return WebhookResult(status="error", action="none", message="Invalid subscription confirmation URL")
    try:
        response = requests.get(str(aws_sns_payload.SubscribeURL), timeout=sns_fetch_timeout_seconds(), allow_redirects=False)
    except requests.RequestException as error:
        log.warning("subscription_confirmation_failed", error_type=type(error).__name__)
        return WebhookResult(status="error", action="none", message="Subscription confirmation failed")
    if response.is_redirect or not 200 <= response.status_code < 300:
        log.warning("subscription_confirmation_failed", response_code=response.status_code)
        return WebhookResult(status="error", action="none", message="Subscription confirmation failed")
    log.info("subscribed_webhook_to_topic")
    log_ops_message(f"Subscribed webhook instance `{reference}` to topic `{aws_sns_payload.TopicArn}`")
    return WebhookResult(status="success", action="log", payload=None, sns_subscription="confirmed")


def validate_sns_payload(awsSnsPayload: AwsSnsPayload, client):
    """Validate the AWS SNS payload using the sns_message_validator library and return the valid payload or raise an HTTPException.
    Args:
        awsSnsPayload (AwsSnsPayload): The AWS SNS payload to be validated.
        client: The Slack WebClient instance to log operational messages.
    Raises:
        HTTPException: If the payload is invalid or if there is an error during validation.
    Returns:
        AwsSnsPayload: The validated AWS SNS payload.
    """
    try:
        valid_payload = AwsSnsPayload.model_validate(awsSnsPayload)
        sns_message_validator.validate_message(message=valid_payload.model_dump())
    except (
        InvalidMessageTypeException,
        InvalidSignatureVersionException,
        SignatureVerificationFailureException,
        InvalidCertURLException,
    ) as e:
        logger.exception("aws_sns_payload_validation_error", error=str(e))
        log_message = "Failed to validate AWS event message"
        if isinstance(e, InvalidMessageTypeException):
            log_message = f"Invalid message type ```{awsSnsPayload.Type}``` in message: ```{awsSnsPayload}```"
        elif isinstance(e, InvalidSignatureVersionException):
            log_message = f"Unexpected signature version ```{awsSnsPayload.SignatureVersion}``` in message: ```{awsSnsPayload}```"
        elif isinstance(e, InvalidCertURLException):
            log_message = f"Invalid certificate URL ```{awsSnsPayload.SigningCertURL}``` in message: ```{awsSnsPayload}```"
        elif isinstance(e, SignatureVerificationFailureException):
            log_message = f"Failed to verify signature ```{awsSnsPayload.Signature}``` in message: ```{awsSnsPayload}```"
        log_ops_message(log_message)
        raise HTTPException(
            status_code=500,
            detail="Failed to validate AWS event message",
        ) from e
    except Exception as e:
        logger.exception(
            "aws_sns_payload_validation_error",
            error=str(e),
        )
        log_ops_message(
            f"Error parsing AWS event message: ```{awsSnsPayload}```",
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to parse AWS event message",
        ) from e
    return valid_payload
