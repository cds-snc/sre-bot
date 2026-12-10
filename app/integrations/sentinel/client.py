import base64
import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime, time
from typing import Any

import requests
import structlog

from integrations.sentinel.settings import get_sentinel_settings

logger = structlog.get_logger()

# The logger the platform's subscription filter selects for SREBot_LegacyEvents_CL (decisions/observability.md).
SENTINEL_LEGACY_LOGGER = "sentinel_legacy"


def _json_default(value: Any) -> Any:
    """Return JSON-safe values for objects not serializable by default encoder."""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _serialize_payload(payload: Any) -> str:
    """Serialize Sentinel payload with safe fallback for datetime-like values."""
    return json.dumps(payload, default=_json_default)


def _payload_size_bytes(payload: Any) -> int | None:
    """Return serialized payload size for diagnostics, if serialization succeeds."""
    try:
        return len(_serialize_payload(payload))
    except Exception:
        return None


def send_event(payload: Any) -> bool:
    # Read at send time: the configuration files are installed after this module is imported.
    settings = get_sentinel_settings()
    customer_id = settings.customer_id
    log_type = settings.log_type
    shared_key = settings.shared_key.get_secret_value()

    if not customer_id or not shared_key:
        logger.error("send_event_error", error="customer_id or shared_key is missing")
        return False

    payload_body = _serialize_payload(payload)
    post_data(customer_id, shared_key, payload_body, log_type)
    return True


def build_signature(
    customer_id: str,
    shared_key: str,
    date: str,
    content_length: int,
    method: str,
    content_type: str,
    resource: str,
) -> str:
    x_headers = "x-ms-date:" + date
    string_to_hash = method + "\n" + str(content_length) + "\n" + content_type + "\n" + x_headers + "\n" + resource
    bytes_to_hash = bytes(string_to_hash, encoding="utf-8")
    decoded_key = base64.b64decode(shared_key)
    encoded_hash = base64.b64encode(hmac.new(decoded_key, bytes_to_hash, digestmod=hashlib.sha256).digest()).decode()
    authorization = f"SharedKey {customer_id}:{encoded_hash}"
    return authorization


def post_data(customer_id: str, shared_key: str, body: str, log_type: str) -> bool:
    # The workspace id is a non-public value: never logged.
    log = logger.bind(log_type=log_type)
    method = "POST"
    content_type = "application/json"
    resource = "/api/logs"
    rfc1123date = datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S GMT")
    content_length = len(body)
    signature = build_signature(
        customer_id,
        shared_key,
        rfc1123date,
        content_length,
        method,
        content_type,
        resource,
    )
    uri = "https://" + customer_id + ".ods.opinsights.azure.com" + resource + "?api-version=2016-04-01"

    headers = {
        "content-type": content_type,
        "Authorization": signature,
        "Log-Type": log_type,
        "x-ms-date": rfc1123date,
    }

    response = requests.post(uri, data=body, headers=headers, timeout=60)
    if response.status_code >= 200 and response.status_code <= 299:
        log.info(
            "sentinel_event_sent",
            content_length=content_length,
        )
        return True

    log.error(
        "sentinel_event_error",
        status_code=response.status_code,
        content_length=content_length,
        response_preview=response.text[:500],
    )
    return False


def log_to_sentinel(event: str, message: Mapping[str, str], *, classic_payload: Mapping[str, Any] | None = None) -> None:
    """Write the legacy envelope as a ``sentinel_legacy`` line, then post to the Data Collector API.

    ``message`` is the caller's allowlist: flat named ids, names and times, never a record, a
    request body, a token or a callback URL (decisions/observability.md); the flat string type
    keeps a nested record out. ``classic_payload``, when given, is what the classic table has
    always received, which its alert rules read; otherwise the post is ``{event, message}``.
    TODO(TASK-171.3): the post and ``classic_payload`` go; the line, which the platform's
    subscription filter forwards to the legacy-events table, stays as the only path.
    """
    structlog.get_logger(SENTINEL_LEGACY_LOGGER).info(event, sentinel_message=dict(message))
    log = logger.bind(event=event)
    is_event_sent = False
    payload = dict(classic_payload) if classic_payload is not None else {"event": event, "message": message}

    try:
        is_event_sent = send_event(payload)
    except Exception as e:
        log.exception("log_to_sentinel_error", error=str(e))

    if is_event_sent:
        log.info("sentinel_event_sent")
    else:
        log.error(
            "sentinel_event_error",
            payload_size_bytes=_payload_size_bytes(payload),
            payload_message_type=type(payload.get("message")).__name__,
        )
