import json
from typing import Any, cast

from fastapi import Request
from pydantic import BaseModel
from slack_sdk import WebClient
from structlog import get_logger

from models.webhooks import (
    AccessRequest,
    AwsSnsPayload,
    SimpleTextPayload,
    WebhookPayload,
    WebhookResult,
)
from modules.webhooks.aws_sns import process_aws_sns_payload
from modules.webhooks.simple_text import process_simple_text_payload
from utils.models import select_best_model

logger = get_logger()


# TODO(TASK-37.5): deleted with this module; the webhooks capability logs no payload either.
def _payload_shape(payload: dict[str, Any]) -> dict[str, Any]:
    """The payload's diagnostic shape: its top-level keys and serialised size, never its values.

    A webhook body can carry tokens and callback URLs in any field, which key-name redaction
    cannot catch (decisions/observability.md, OWASP Logging Cheat Sheet: data to exclude).
    """
    return {"payload_keys": sorted(str(key) for key in payload), "payload_bytes": len(json.dumps(payload, default=str))}


def _get_bot_client(request: Request) -> WebClient | None:
    bot = getattr(request.app.state, "bot", None)
    if bot is None:
        return None
    return getattr(bot, "client", None)


def validate_payload(
    payload_dict: dict,
    priorities: dict[type[BaseModel], int] | None = None,
) -> tuple[type[BaseModel], Any] | None:
    """
    Wrapper around select_best_model to validate incoming webhook payloads.

    Args:
        payload (dict): The incoming webhook payload, either as a JSON string or a dictionary.
        priorities (Optional[Dict[Type[BaseModel], int]]): Optional dictionary of model priorities.

    Returns:
        Optional[BaseModel]: The validated payload as a Pydantic model, or None if validation fails.
    """
    models: list[type[BaseModel]] = [
        WebhookPayload,
        AwsSnsPayload,
        AccessRequest,
        SimpleTextPayload,
    ]

    selected_model = select_best_model(payload_dict, models, priorities)
    if selected_model:
        model, validated_payload = selected_model
        logger.debug(
            "payload_validation_success",
            model=model.__name__,
            **_payload_shape(validated_payload.model_dump()),
        )
        return model, validated_payload
    else:
        logger.error("payload_validation_failure", **_payload_shape(payload_dict))
        return None


def handle_webhook_payload(
    payload_dict: dict,
    request: Request,
    instance_ref: str | None = None,
) -> WebhookResult:
    """Process and validate the webhook payload; ``instance_ref`` names the instance to the SNS sender floor.

    Returns:
        dict: A dictionary containing:
            - status (str): The status of the operation (e.g., "success", "error").
            - action (Literal["post", "log", "none"]): The action to take.
            - payload (Optional[WebhookPayload]): The payload to post, if applicable.
    """
    logger.debug("processing_webhook_payload", **_payload_shape(payload_dict))
    payload_validation_result = validate_payload(payload_dict)

    webhook_result = WebhookResult(status="error", message="Failed to process payload for unknown reasons")
    if payload_validation_result is not None:
        payload_type, validated_payload = payload_validation_result
    else:
        error_message = "No matching model found for payload"
        return WebhookResult(
            status="error",
            message=error_message,
            matched_payload_type=None,
        )

    match payload_type.__name__:
        case "WebhookPayload":
            webhook_result = WebhookResult(status="success", action="post", payload=validated_payload)
        case "AwsSnsPayload":
            aws_sns_payload_instance = cast(AwsSnsPayload, validated_payload)
            bot_client = _get_bot_client(request)
            if bot_client is None:
                webhook_result = WebhookResult(
                    status="error",
                    action="none",
                    message="Slack bot not initialized",
                )
            else:
                webhook_result = process_aws_sns_payload(aws_sns_payload_instance, bot_client, instance_ref)

        case "AccessRequest":
            message = str(cast(AccessRequest, validated_payload).model_dump())
            webhook_result = WebhookResult(
                status="success",
                action="post",
                payload=WebhookPayload(text=message),
            )

        case "SimpleTextPayload":
            simple_text_payload = cast(SimpleTextPayload, validated_payload)
            webhook_result = process_simple_text_payload(simple_text_payload)

        case _:
            webhook_result = WebhookResult(
                status="error",
                message="No matching model found for payload",
            )

    webhook_result.matched_payload_type = payload_type.__name__

    return webhook_result
