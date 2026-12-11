import contextvars
import json
import math
from collections.abc import Mapping
from typing import Any

import structlog
import svcs
from fastapi import APIRouter, BackgroundTasks, Body, FastAPI, HTTPException, Request
from slack_sdk import WebClient

from capabilities.webhooks.api import DeliveryShape, SnsSubscriptionChange, observe_delivery, record_sns_subscription
from infrastructure.security import get_limiter
from integrations.sentinel import log_to_sentinel
from models.webhooks import WebhookPayload
from modules.slack import webhooks
from modules.webhooks.base import handle_webhook_payload
from modules.webhooks.slack import hydrate_ip_addresses, map_emails_to_slack_users

logger = structlog.get_logger()
router = APIRouter(tags=["Webhooks"])
limiter = get_limiter()

SIGNATURE_HEADER_CANDIDATES = (
    "x-hub-signature",
    "x-hub-signature-256",
    "x-webhook-signature",
)

# TODO(TASK-37.5): delete with this route; it maps the legacy classification onto the observed shapes.
_OBSERVED_SHAPES = {
    "AwsSnsPayload": DeliveryShape.AWS_SNS,
    "WebhookPayload": DeliveryShape.SLACK_JSON,
    "SimpleTextPayload": DeliveryShape.TEXT,
    "AccessRequest": DeliveryShape.ACCESS_REQUEST,
}


def _get_bot_client(request: Request) -> WebClient | None:
    bot = getattr(request.app.state, "bot", None)
    if bot is None:
        return None
    return getattr(bot, "client", None)


# TODO(TASK-37.5): delete with this route and the classic Sentinel post it feeds.
_CLASSIC_MASK = "***REDACTED***"


def _classic_message(webhook: dict[str, Any], payload: dict[str, Any], webhook_id: str) -> dict[str, Any]:
    """The classic table's ``webhook_sent`` message without the URL token.

    The stored record loses its ``id``; every other occurrence of the token, in a key or a
    string value at any depth (the incident "ignore" button's value, or a sender that put its
    own URL in the payload), becomes the log pipeline's redaction mask. The rest is what the
    classic alert rules read; the payload posted to Slack is not changed.
    """
    record = {name: value for name, value in webhook.items() if name != "id"}
    return {"webhook": _without_token(record, webhook_id), "payload": _without_token(payload, webhook_id)}


def _without_token(value: Any, webhook_id: str) -> Any:
    """A copy of ``value`` with the URL token masked in every string, dictionary key and list item."""
    if isinstance(value, str):
        return value.replace(webhook_id, _CLASSIC_MASK)
    if isinstance(value, dict):
        return {_without_token(key, webhook_id): _without_token(item, webhook_id) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_token(item, webhook_id) for item in value]
    return value


# TODO(TASK-37.5): delete with this route; the pipeline's entry point logs its own mount.
def _mount(path: str) -> str:
    """Name the mount a request arrived on: the durable bare ``/hook`` or the versioned ``/api/v1/hook``."""
    return "api_v1" if path.startswith("/api/v1/") else "bare"


def _signing_indicator_present(request: Request) -> bool:
    headers = request.headers
    if any(header_name in headers for header_name in SIGNATURE_HEADER_CANDIDATES):
        return True
    return any("signature" in header_name.lower() for header_name in headers)


# TODO(TASK-37.5): delete with this route, which records what each delivery showed.
def _observe_delivery(
    app: FastAPI, webhook_id: str, shape: DeliveryShape, content_type: str | None, topic_arn: str | None
) -> None:
    """Record what an answered delivery showed through the webhooks capability; an app without a service registry records nothing."""
    try:
        registry = svcs.fastapi.get_registry(app)
    except LookupError:
        return
    with svcs.Container(registry) as services:
        observe_delivery(services, webhook_id, shape, content_type, topic_arn)


# TODO(TASK-37.5): delete with this route; the pipeline records its own subscription changes.
async def _record_sns_subscription(app: FastAPI, change: SnsSubscriptionChange, topic_arn: str, instance_ref: str | None) -> None:
    """Record an SNS subscription change on the audit trail after the answer; an app without a service registry records nothing."""
    try:
        registry = svcs.fastapi.get_registry(app)
    except LookupError:
        return
    async with svcs.Container(registry) as services:
        await record_sns_subscription(services, change, topic_arn, instance_ref)


@router.post("/hook/{webhook_id}")
@limiter.limit(
    "300/minute"
)  # since some slack channels use this for alerting, we want to be generous with the rate limiting on this one
def handle_webhook(
    webhook_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    payload: dict[Any, Any] | str = Body(...),  # noqa: B008 -- FastAPI dependency injection requires a call in the default
):
    """Handle incoming webhook requests and post to Slack channel.

    Emits a `webhook_invocation` event with request-origin fingerprint metadata
    to seed sender inventory analysis per instance and matched payload type.
    This supports migration from legacy unsigned webhook senders toward signed
    authentication tiers while keeping request handling behavior unchanged.

    The URL ``webhook_id`` is the legacy credential and is never logged: once the record
    is read, ``instance_ref`` and ``mount`` are bound for every log line of the request,
    and the fingerprint names the instance, its name and channel (decisions/security.md).

    Query example (CloudWatch Logs Insights):
    fields @timestamp, instance_ref, webhook_name, mount, matched_payload_type, signing_indicator_present
    | filter event = "webhook_invocation"
    | stats count() by instance_ref, webhook_name, matched_payload_type

    Args:
        webhook_id (str): The ID of the webhook to handle.
        request (Request): The incoming HTTP request.
        payload (Union[Dict[Any, Any], str]): The incoming webhook payload, either as
            a JSON string or a dictionary.

    Raises:
        HTTPException: If the webhook is not found, not active, or if there are issues
            with payload validation or posting to Slack.
    Returns:
        dict: A dictionary indicating success if the message was posted successfully.
    """
    mount = _mount(request.url.path)
    source_address = request.client.host if request.client else "unknown"
    log = logger.bind(
        mount=mount,
        user_agent=request.headers.get("user-agent"),
        ip_address=source_address,
    )

    fingerprint: dict[str, Any] = {
        "instance_ref": None,
        "mount": mount,
        "ip_address": source_address,
        "user_agent": request.headers.get("user-agent"),
        "signing_indicator_present": _signing_indicator_present(request),
        "matched_payload_type": None,
    }
    bound: Mapping[str, contextvars.Token[Any]] = {}

    try:
        if isinstance(payload, dict):
            payload_dict = payload
        else:
            try:
                payload_dict = json.loads(payload)
            except json.JSONDecodeError as e:
                log.error("payload_validation_error", error=str(e), body_length=len(payload))
                raise HTTPException(status_code=400, detail=str(e)) from e

        try:
            webhook = webhooks.get_webhook(webhook_id)
        except webhooks.WebhookStoreUnavailableError as e:
            # The store failure is already logged with its classification; answer an
            # explicit, generic 503 so senders retry and no traceback reaches the server log.
            # Retry-After only accepts whole seconds, so round the hint up.
            headers = {"Retry-After": str(math.ceil(e.retry_after))} if e.retry_after else None
            raise HTTPException(status_code=503, detail="Service temporarily unavailable", headers=headers) from e
        if not webhook:
            raise HTTPException(status_code=404, detail="Webhook not found")

        instance_ref = webhook.get("instance_ref", {}).get("S")
        fingerprint |= {
            "instance_ref": instance_ref,
            "webhook_name": webhook.get("name", {}).get("S"),
            "channel": webhook.get("channel", {}).get("S"),
        }
        bound = structlog.contextvars.bind_contextvars(instance_ref=instance_ref, mount=mount)

        # state, once written, decides over the legacy flag; an unreadable value is not active.
        # TODO(TASK-37.5): delete with the legacy route.
        if webhooks.webhook_enabled(webhook) is not True:
            log.info("webhook_not_active", error="Webhook is not active")
            raise HTTPException(status_code=404, detail="Webhook not active")
        webhooks.increment_invocation_count(webhook_id)

        webhook_result = handle_webhook_payload(payload_dict, request, instance_ref)
        fingerprint["matched_payload_type"] = webhook_result.matched_payload_type

        if webhook_result.refused:
            # The SNS sender floor refused the topic's account; nothing was fetched or posted.
            raise HTTPException(status_code=403, detail="Sender not allowed")

        if webhook_result.sns_subscription is not None:
            background_tasks.add_task(
                _record_sns_subscription,
                request.app,
                SnsSubscriptionChange(webhook_result.sns_subscription),
                str(payload_dict.get("TopicArn", "")),
                instance_ref,
            )

        if webhook_result.status == "error":
            status_code = 400
            if webhook_result.message == "Slack bot not initialized":
                status_code = 503
            raise HTTPException(
                status_code=status_code,
                detail=webhook_result.message or "Invalid payload",
            )

        # TODO(TASK-37.5): the observation runs after the answer and only when it is not an error;
        # an SNS message reaches here only once its signature verified, so its topic is the signed one.
        observed_shape = _OBSERVED_SHAPES.get(webhook_result.matched_payload_type or "")
        if observed_shape is not None:
            topic_arn = payload_dict.get("TopicArn") if observed_shape is DeliveryShape.AWS_SNS else None
            background_tasks.add_task(
                _observe_delivery, request.app, webhook_id, observed_shape, request.headers.get("content-type"), topic_arn
            )

        if webhook_result.action == "post" and isinstance(webhook_result.payload, WebhookPayload):
            webhook_payload = webhook_result.payload
            webhook_payload = map_emails_to_slack_users(webhook_payload)
            webhook_payload = hydrate_ip_addresses(webhook_payload)
            webhook_payload.channel = webhook["channel"]["S"]
            hook_type = webhook.get("hook_type", {}).get("S", "alert")  # Default to "alert" if hook_type is missing
            if hook_type == "alert":
                webhook_payload = append_incident_buttons(webhook_payload, webhook_id)

            webhook_payload_parsed = webhook_payload.model_dump(exclude_none=True)

            bot_client = _get_bot_client(request)
            if bot_client is None:
                log.error("slack_bot_unavailable")
                raise HTTPException(
                    status_code=503,
                    detail="Slack bot not initialized",
                )

            try:
                bot_client.api_call("chat.postMessage", json=webhook_payload_parsed)
                line_message = {"instance_ref": instance_ref} if instance_ref else {}
                log_to_sentinel(
                    "webhook_sent",
                    line_message | {"channel": webhook_payload.channel, "source_address": source_address},
                    classic_payload={
                        "event": "webhook_sent",
                        "message": _classic_message(webhook, webhook_payload_parsed, webhook_id),
                    },
                )

            except Exception as e:
                log.exception(
                    "webhook_posting_error",
                    error=str(e),
                )
                raise HTTPException(status_code=500, detail="Failed to send message") from e

        return {"ok": True}
    finally:
        log.info("webhook_invocation", **fingerprint)
        structlog.contextvars.reset_contextvars(**bound)


def append_incident_buttons(payload: WebhookPayload, webhook_id) -> WebhookPayload:
    if payload.attachments is None:
        payload.attachments = []
    elif isinstance(payload.attachments, str):
        payload.attachments = [payload.attachments]
    payload.attachments += [
        {
            "fallback": "Incident",
            "callback_id": "incident.response.alert_buttons",
            "color": "#3AA3E3",
            "attachment_type": "default",
            "actions": [
                {
                    "name": "call-incident",
                    "text": "🎉   Call incident ",
                    "type": "button",
                    "value": payload.text,
                    "style": "primary",
                },
                {
                    "name": "ignore-incident",
                    "text": "🙈   Acknowledge and ignore",
                    "type": "button",
                    "value": webhook_id,
                    "style": "default",
                },
            ],
        }
    ]
    return payload
