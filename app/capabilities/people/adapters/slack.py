"""The Slack workspace listing: ``users.list`` read in full through the Slack client factory.

Reads only (decisions/transport-slack.md): the async read client carries the SDK's connection,
rate-limit and server-error retry handlers, and a page that still fails is classified by
``classify_slack_error`` and fails the whole listing, since an import must never act on part of
the workspace. Slack recommends at most 200 users a page and a cursor until it comes back empty
(users.list, Tier 2).

``SlackDirectMessages`` reads a link notice's reader with ``users.info`` (``include_locale``) on the
read client and sends with ``chat.postMessage`` to the user id on the rate-limit-only write handle,
both built with no retry of their own, since the notice job owns its retry and a rate limit stops its
run (decisions/outbound-clients.md).
Every refusal is classified for the job, never raised: a reader Slack says is gone, a fault of the
bot's own token, a rate limit, or worth another try (any code Slack's error table does not name).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import aiohttp
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from capabilities.people.domain import Delivery, DeliveryFailure, SlackMember, SlackReader
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from integrations.slack.client import classify_slack_error, get_async_slack_web_client, get_async_slack_write_client
from integrations.slack.settings import get_slack_settings

PAGE_SIZE = 200
SLACKBOT = "USLACKBOT"


@dataclass(frozen=True, slots=True)
class SlackWorkspace:
    """The configured Slack workspace's ids: its team, and its Enterprise org when it belongs to one."""

    team_id: str | None
    enterprise_id: str | None


def configured_workspace() -> SlackWorkspace | None:
    """The workspace the [slack.tenant] entry names; ``None`` when none is configured."""
    tenant = get_slack_settings().tenant
    return SlackWorkspace(tenant.team_id, tenant.enterprise_id) if tenant is not None else None


def _flag(user: dict[str, Any], name: str) -> bool:
    return user.get(name) is True


def member_from(user: dict[str, Any]) -> SlackMember:
    """A Slack user object as a member: keyed by the Enterprise-wide id when Slack gives one."""
    profile = user.get("profile") or {}
    enterprise = user.get("enterprise_user") or {}
    user_id = str(enterprise.get("id") or user.get("id") or "")
    name = profile.get("real_name") or user.get("real_name") or profile.get("display_name")
    return SlackMember(
        user_id=user_id,
        team_id=user.get("team_id"),
        enterprise_id=enterprise.get("enterprise_id"),
        display_name=name or None,
        email=profile.get("email") or None,
        deleted=_flag(user, "deleted"),
        bot=_flag(user, "is_bot") or _flag(user, "is_workflow_bot") or bool(profile.get("bot_id")) or user.get("id") == SLACKBOT,
        guest=_flag(user, "is_restricted") or _flag(user, "is_ultra_restricted"),
        invited=_flag(user, "is_invited_user"),
        stranger=_flag(user, "is_stranger") or _flag(user, "is_external"),
        email_confirmed=_flag(user, "is_email_confirmed"),
    )


class SlackWorkspaceMembers:
    """The configured workspace's users through the bot's read client; one client per listing."""

    def __init__(self, client: Callable[[], AsyncWebClient] = get_async_slack_web_client, *, page_size: int = PAGE_SIZE) -> None:
        self._client = client
        self._page_size = page_size

    async def list_members(self) -> OperationResult[list[SlackMember]]:
        """Every page of ``users.list``, by cursor; any failed page fails the listing."""
        client = self._client()
        members: list[SlackMember] = []
        cursor: str | None = None
        while True:
            arguments: dict[str, Any] = {"limit": self._page_size}
            if cursor:
                arguments = {"cursor": cursor} | arguments
            try:
                response = await client.users_list(**arguments)
            except SlackApiError as exc:
                status, code, retry_after = classify_slack_error(exc)
                return OperationResult.error(status, "the Slack member listing failed", code, retry_after=retry_after)
            except TimeoutError:
                return OperationResult.transient_error("the Slack member listing timed out", error_code=ErrorCode.TIMEOUT)
            except aiohttp.ClientError:
                return OperationResult.transient_error(
                    "the Slack member listing did not complete", error_code=ErrorCode.CONNECTION_ERROR
                )
            members.extend(member_from(user) for user in response.get("members") or [])
            cursor = (response.get("response_metadata") or {}).get("next_cursor") or None
            if not cursor:
                return OperationResult.success(data=members)


# Refusals that name a reader who cannot receive the message, which Slack's shared error table files as
# a fault of the token (ekm_access_denied) or does not name (users.info, conversations.open codes).
_READER_GONE = frozenset({"user_not_visible", "user_disabled", "ekm_access_denied"})
_UNREACHABLE = (TimeoutError, aiohttp.ClientError)


def _failure(exc: SlackApiError) -> DeliveryFailure:
    """How a Slack refusal ends a notice for its reader."""
    code = exc.response.get("error")
    code = code if isinstance(code, str) and code else "unknown"
    if code in _READER_GONE:
        return DeliveryFailure(Delivery.GONE, code)
    try:
        status, _, _ = classify_slack_error(exc)
    except SlackApiError:
        return DeliveryFailure(Delivery.RETRY, code)
    if status is OperationStatus.UNAUTHORIZED:
        return DeliveryFailure(Delivery.OPERATOR_FAULT, code)
    if status in (OperationStatus.NOT_FOUND, OperationStatus.PERMANENT_ERROR):
        return DeliveryFailure(Delivery.GONE, code)
    if code == "ratelimited":
        return DeliveryFailure(Delivery.RATE_LIMITED, code)
    return DeliveryFailure(Delivery.RETRY, code)


class SlackDirectMessages:
    """A link notice's reader and message through the bot token's Slack clients."""

    def __init__(
        self,
        reads: Callable[[], AsyncWebClient] | None = None,
        writes: Callable[[], AsyncWebClient] | None = None,
    ) -> None:
        self._reads = (reads or (lambda: get_async_slack_web_client(retries=0)))()
        self._writes = (writes or (lambda: get_async_slack_write_client(rate_limit_retries=0)))()

    async def reader(self, user_id: str) -> SlackReader | DeliveryFailure:
        """The user with their locale and whether Slack still has them, or why Slack would not say."""
        try:
            response = await self._reads.users_info(user=user_id, include_locale=True)
        except SlackApiError as exc:
            return _failure(exc)
        except _UNREACHABLE:
            return DeliveryFailure(Delivery.RETRY, "unreachable")
        user: dict[str, Any] = response.get("user") or {}
        locale = user.get("locale")
        return SlackReader(
            user_id=user_id,
            locale=locale if isinstance(locale, str) and locale else None,
            deleted=_flag(user, "deleted"),
            bot=_flag(user, "is_bot"),
        )

    async def send(self, user_id: str, text: str) -> DeliveryFailure | None:
        """Send ``text`` in the bot's direct message with the user, without link previews; ``None`` once accepted."""
        try:
            await self._writes.chat_postMessage(channel=user_id, text=text, unfurl_links=False, unfurl_media=False)
        except SlackApiError as exc:
            return _failure(exc)
        except _UNREACHABLE:
            return DeliveryFailure(Delivery.RETRY, "unreachable")
        return None
