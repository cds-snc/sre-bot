"""``ConversationPoster`` over the Slack Web API: the handover post, its failure notice and the swap notices.

A channel post first reads the channel: an archived channel, or a private one the bot is not in, is
not writable; a public channel the bot is not in is joined. Every refusal that means "this channel
cannot take the bot's post" is ``CONVERSATION_NOT_WRITABLE``, so the caller tells the administrators
once instead of retrying. A rate limit is ``RATE_LIMITED`` (Slack posted nothing), and a timeout or an
unreachable Slack is a ``TRANSIENT_ERROR`` whose post may have landed. A code the Slack error table
does not name propagates to the job's error boundary.
"""

from collections.abc import Mapping
from typing import Any

import aiohttp
import structlog
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from integrations.slack.client import classify_slack_error, get_async_slack_web_client, get_async_slack_write_client
from integrations.slack.settings import get_slack_settings

logger = structlog.get_logger()

_UNREACHABLE = (TimeoutError, aiohttp.ClientError)
# Refusals for the channel itself that Slack's error table does not classify as not writable.
_CHANNEL_REFUSED = frozenset({"channel_not_found", "method_not_supported_for_channel_type"})


class SlackConversationPoster:
    """Posts in Slack channels and direct messages with the bot token."""

    def __init__(self, *, reads: AsyncWebClient | None = None, writes: AsyncWebClient | None = None) -> None:
        self._reads = reads or get_async_slack_web_client()
        self._writes = writes or get_async_slack_write_client()

    async def post(self, channel_id: str, text: str) -> OperationResult[None]:
        """Join the public channel when needed, then post ``text`` without link previews."""
        try:
            info = await self._reads.conversations_info(channel=channel_id)
        except SlackApiError as exc:
            return _failure("info", exc)
        except _UNREACHABLE:
            return _unreachable("info")
        channel: Mapping[str, Any] = info.get("channel") or {}
        if channel.get("is_archived"):
            return _not_writable("is_archived")
        if channel.get("is_member") is not True:
            if channel.get("is_private"):
                return _not_writable("not_in_channel")
            try:
                await self._writes.conversations_join(channel=channel_id)
            except SlackApiError as exc:
                return _failure("join", exc)
            except _UNREACHABLE:
                return _unreachable("join")
        return await self._post_message(channel_id, text)

    async def direct_message(self, user_id: str, text: str) -> OperationResult[None]:
        """Send ``text`` in the bot's direct message with the user; any Slack refusal is a result, never raised."""
        return await self._post_message(user_id, text, contain=True)

    async def user_locale(self, user_id: str) -> OperationResult[str]:
        """The locale Slack names for the user (``users.info`` with ``include_locale``); a refusal is a result."""
        try:
            response = await self._reads.users_info(user=user_id, include_locale=True)
        except SlackApiError as exc:
            return _failure("users_info", exc, contain=True)
        except _UNREACHABLE:
            return _unreachable("users_info")
        user: Mapping[str, Any] = response.get("user") or {}
        locale = user.get("locale")
        if not isinstance(locale, str) or not locale:
            return OperationResult.permanent_error("Slack users_info named no locale", ErrorCode.NOT_FOUND)
        return OperationResult.success(locale)

    async def _post_message(self, channel: str, text: str, *, contain: bool = False) -> OperationResult[None]:
        try:
            await self._writes.chat_postMessage(channel=channel, text=text, unfurl_links=False, unfurl_media=False)
        except SlackApiError as exc:
            return _failure("post", exc, contain=contain)
        except _UNREACHABLE:
            return _unreachable("post")
        return OperationResult.success()


def _failure[T](operation: str, exc: SlackApiError, *, contain: bool = False) -> OperationResult[T]:
    """A Slack refusal as a result: the channel's own refusals are not writable.

    An unclassified code propagates to the job's error boundary, unless ``contain``: a best-effort
    call made after a change was saved (a direct message, a locale read) answers it as a permanent
    error, so the saved change is still confirmed.
    """
    code = exc.response.get("error")
    settings = get_slack_settings()
    if code in _CHANNEL_REFUSED or code in settings.not_writable_errors:
        return _not_writable(str(code))
    try:
        status, classified, retry_after = classify_slack_error(exc)
    except SlackApiError:
        if not contain:
            raise
        status, classified, retry_after = OperationStatus.PERMANENT_ERROR, str(code), None
    logger.warning("oncall_slack_call_failed", operation=operation, slack_error=classified, status=status.value)
    error_code = ErrorCode.RATE_LIMITED if classified == "ratelimited" else classified
    return OperationResult(
        status=status, message=f"Slack {operation} failed: {classified}", error_code=error_code, retry_after=retry_after
    )


def _not_writable[T](code: str) -> OperationResult[T]:
    return OperationResult.permanent_error(f"the channel cannot take the post: {code}", ErrorCode.CONVERSATION_NOT_WRITABLE)


def _unreachable[T](operation: str) -> OperationResult[T]:
    return OperationResult(status=OperationStatus.TRANSIENT_ERROR, message=f"Slack {operation} did not answer")
