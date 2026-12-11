import asyncio
import re
from typing import Literal

import httpx
from slack_sdk import WebClient
from structlog import get_logger

from capabilities.webhooks.api import sns_sender_listed
from contracts.operations.codes import ErrorCode
from contracts.operations.status import OperationStatus
from features.notify_key_leak.settings import get_notify_api_key_leak_settings
from integrations.notify import build_notify_client, classify_notify_error, get_notify_settings
from models.webhooks import AwsSnsPayload
from modules.webhooks.aws_sns_notification import AwsNotificationPattern

logger = get_logger()

type RevocationOutcome = Literal["revoked", "already_revoked", "not_found", "error"]


# TODO(TASK-37.5): deleted with the legacy SNS patterns; the webhooks Notify handler revokes keys instead.
def revoke_api_key(
    api_key: str, api_type: str, github_repo: str, source: str, *, key_name: str, service_id: str
) -> RevocationOutcome:
    """Ask GC Notify to revoke a leaked API key: "revoked" (201), "already_revoked" or "not_found" (200, by result) or "error".

    The SNS route is a sync handler, so this runs the async request with one ``asyncio.run``.
    The logs name the key by ``key_name`` and ``service_id``, never by its value. Classified
    failures and a missing [notify.tenant] are "error"; unexpected exceptions propagate.

    Replay: the client never re-sends a request it sent, but Notify's endpoint is not
    side-effect idempotent: a repeated report answers 201 again, re-emails the service owners
    and moves the recorded revocation time. Each SNS redelivery therefore revokes again; the
    tolerance is recorded in decisions/reliability.md until the webhooks cutover.
    """
    return asyncio.run(_revoke_api_key(api_key, api_type, github_repo, source, key_name=key_name, service_id=service_id))


async def _revoke_api_key(
    api_key: str, api_type: str, github_repo: str, source: str, *, key_name: str, service_id: str
) -> RevocationOutcome:
    log = logger.bind(api_key_name=key_name, service_id=service_id, api_type=api_type, github_repo=github_repo, source=source)
    settings = get_notify_settings()
    if settings.tenant is None:
        log.warning("revoke_api_key_not_configured")
        return "error"
    report = {"token": api_key, "type": api_type, "url": github_repo, "source": source}
    try:
        async with build_notify_client(settings) as client:
            response = await client.post("/sre-tools/api-key-revoke", json=report)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        status, error_code, _ = classify_notify_error(exc)
        response_code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        log.error("revoke_api_key_error", status=status.value, error_code=error_code, response_code=response_code)
        return "error"
    if response.status_code == 201:
        log.info("revoke_api_key_success")
        return "revoked"
    if response.status_code == 200:
        if _result_of(response) == "already_revoked":
            log.info("revoke_api_key_already_revoked")
            return "already_revoked"
        log.warning("revoke_api_key_not_found")
        return "not_found"
    log.error(
        "revoke_api_key_error",
        status=OperationStatus.PERMANENT_ERROR.value,
        error_code=ErrorCode.HTTP_ERROR,
        response_code=response.status_code,
    )
    return "error"


def _result_of(response: httpx.Response) -> object:
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("result") if isinstance(body, dict) else None


def send_message_to_notify_channel(client: WebClient, blocks: list[dict]):
    """Send message to the Notify channel the environment's configuration names."""
    channel_id = get_notify_api_key_leak_settings().channel_id
    if not channel_id:
        raise ValueError("notify_api_key_leak.channel_id is not set")
    client.chat_postMessage(channel=channel_id, blocks=blocks)


def handle_api_key_detected(payload: AwsSnsPayload, client: WebClient) -> list[dict]:
    """
    Handle API key detection notifications from AWS SNS.

    Only a topic in a listed sender account may trigger a revoke, in either mode of the sender
    floor (decisions/security.md Webhooks); any other report is dropped with no post.

    Args:
        payload: The AwsSnsPayload containing the API key detection information
        client: The Slack WebClient instance

    Returns:
        List of Slack blocks formatted for the API key detection notification
    """
    if not sns_sender_listed(payload.TopicArn):
        # The route already logged the unlisted sender on security_audit; a revoke is never run for one.
        logger.warning("api_key_revoke_skipped_unlisted_sender")
        return []

    msg = payload.Message or ""

    # Extract API key details using regex
    regex = r"API Key with value token='(\w.+)', type='(\w.+)' and source='(\w.+)' has been detected in url='(\w.+)'!"
    match = re.search(regex, msg)

    if not match:
        logger.warning("failed_to_parse_api_key_detection_message", message_length=len(msg))
        return []

    api_key = match.groups()[0]
    key_type = match.groups()[1]
    source = match.groups()[2]
    github_repo = match.groups()[3]

    # Extract the service id from the API key
    api_regex = r"(?P<prefix>gcntfy-)(?P<keyname>.*)(?P<service_id>[-A-Za-z0-9]{36})-(?P<key_id>[-A-Za-z0-9]{36})"
    pattern = re.compile(api_regex)
    service_match = pattern.search(api_key)

    if service_match:
        service_id = service_match.group("service_id")
        # Extract the API key name (remove prefix and suffix)
        api_key_name = api_key[7 : len(api_key) - 74]
    else:
        service_id = "Unknown"
        api_key_name = "Unknown Key"

    oncall_group_id = get_notify_api_key_leak_settings().oncall_group_id
    if not oncall_group_id:
        raise ValueError("notify_api_key_leak.oncall_group_id is not set")

    # Attempt to revoke the API key
    revocation_result = revoke_api_key(api_key, key_type, github_repo, source, key_name=api_key_name, service_id=service_id)

    if revocation_result == "revoked":
        revoke_api_key_message = f"API key {api_key_name} has been successfully revoked."
        header_text = "🙀 Notify API Key has been exposed and revoked! 😌"
    elif revocation_result == "already_revoked":
        revoke_api_key_message = f"API key {api_key_name} had already been revoked."
        header_text = "🙀 Notify API Key has been exposed but was already revoked! 😌"
    elif revocation_result == "not_found":
        revoke_api_key_message = f"API key {api_key_name} was not found. Check it in GC Notify."
        header_text = "🙀 Notify API Key has been exposed but was not found! 🤔"
    else:
        revoke_api_key_message = f"API key {api_key_name} could not be revoked due to an error."
        header_text = "🙀 Notify API Key has been exposed but could not be revoked! 😱"

    blocks = [
        {"type": "section", "text": {"type": "mrkdwn", "text": " "}},
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f"{header_text}"},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"Notify API Key Name {api_key_name} from service id {service_id} "
                    f"was committed in github file {github_repo}.\n"
                    f"(cc <!subteam^{oncall_group_id}|notify-oncall>)"
                ),
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*{revoke_api_key_message}*",
            },
        },
    ]

    # Send the message to the notify ops channel
    send_message_to_notify_channel(client, blocks)

    return blocks


def is_api_key_detected(payload: AwsSnsPayload, parsed_message: str | dict) -> bool:
    """
    Check if the AWS SNS message is an API key detection notification.

    Args:
        payload: The AwsSnsPayload to check
        parsed_message: The parsed message content

    Returns:
        True if this is an API key detection notification, False otherwise
    """
    message = payload.Message or ""
    return "API Key with value token=" in message


API_KEY_DETECTED_HANDLER: AwsNotificationPattern = AwsNotificationPattern(
    name="api_key_detected",
    match_type="callable",
    match_target="message",
    pattern="modules.webhooks.patterns.aws_sns_notification.api_key_detected.is_api_key_detected",
    handler="modules.webhooks.patterns.aws_sns_notification.api_key_detected.handle_api_key_detected",
    priority=60,  # High priority for security-related notifications
    enabled=True,
)
