"""``OutcomeAnnouncer`` on Slack (decisions/platform-entrypoints.md Path B).

Every value is escaped for mrkdwn, the limit is measured on the escaped text, and only then is the
trusted on-call mention added (decisions/security.md Webhooks, Output encoding).
"""

import aiohttp
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from contracts.operations import ErrorCode, OperationResult
from contracts.workplace import WorkplaceSystem
from features.notify_key_leak.domain import Announcement
from features.notify_key_leak.interfaces import OutcomeAnnouncer
from features.notify_key_leak.settings import NotifyApiKeyLeakSettings
from integrations.slack.client import classify_slack_error, get_async_slack_write_client
from integrations.slack.settings import get_slack_settings

# Slack API fact (docs.slack.dev, section block), not tuning.
SECTION_TEXT_CHARS = 3000

_ELLIPSIS = "…"
_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}


def _escaped(text: str, budget: int) -> str:
    """Escape ``text``, cut on a whole escaped character so the result fits ``budget``."""
    pieces = [_ESCAPES.get(character, character) for character in text]
    if sum(map(len, pieces)) <= budget:
        return "".join(pieces)
    kept: list[str] = []
    room = budget - len(_ELLIPSIS)
    for piece in pieces:
        if len(piece) > room:
            break
        kept.append(piece)
        room -= len(piece)
    return "".join(kept) + _ELLIPSIS


def _section(text: str) -> dict[str, object]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text, "verbatim": True}}


class SlackOutcomeAnnouncer(OutcomeAnnouncer):
    """Announces in the configured Slack tenant, mentioning the on-call group when one is set."""

    def __init__(self, client: AsyncWebClient, *, tenant: str | None, oncall_group_id: str) -> None:
        self._client = client
        self._tenant = tenant
        self._oncall_group_id = oncall_group_id

    async def announce(self, announcement: Announcement) -> OperationResult[None]:
        """Post one section per language, then the mention; a failure is classified, never retried here."""
        conversation = announcement.conversation
        if conversation.system is not WorkplaceSystem.SLACK or conversation.tenant != self._tenant:
            return OperationResult.permanent_error(
                "the conversation is not in the configured Slack tenant", ErrorCode.TENANT_MISMATCH
            )
        bodies = dict(announcement.body.parts)
        blocks = []
        for language, title in announcement.title.parts:
            heading = f"*{_escaped(title, SECTION_TEXT_CHARS // 2)}*\n"
            blocks.append(_section(heading + _escaped(bodies.get(language, ""), SECTION_TEXT_CHARS - len(heading))))
        if self._oncall_group_id:
            blocks.append(_section(f"<!subteam^{self._oncall_group_id}>"))
        try:
            await self._client.chat_postMessage(
                channel=conversation.conversation_id,
                text=_escaped(announcement.title.plain_text(), SECTION_TEXT_CHARS),
                blocks=blocks,
                unfurl_links=False,
                unfurl_media=False,
            )
        except SlackApiError as exc:
            status, code, retry_after = classify_slack_error(exc)
            return OperationResult.error(status=status, message="slack post failed", error_code=code, retry_after=retry_after)
        except TimeoutError:
            return OperationResult.transient_error("slack post timed out", ErrorCode.TIMEOUT)
        except aiohttp.ClientError:
            return OperationResult.transient_error("slack post did not complete", ErrorCode.CONNECTION_ERROR)
        return OperationResult.success()


def build_outcome_announcer(settings: NotifyApiKeyLeakSettings) -> SlackOutcomeAnnouncer:
    """The announcer on the bot's write handle, with no in-process retry: the inbox is the one retry point."""
    tenant = get_slack_settings().tenant
    return SlackOutcomeAnnouncer(
        get_async_slack_write_client(timeout_seconds=settings.post_timeout_seconds, rate_limit_retries=0),
        tenant=None if tenant is None else tenant.tenant_id,
        oncall_group_id=settings.oncall_group_id,
    )
