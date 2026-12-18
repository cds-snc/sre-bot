"""Slack adapters implementing ``IncidentTranscriptReader`` and ``IncidentConversation`` on the Slack Web API.

``SlackIncidentTranscriptReader`` owns everything Slack-shaped about a
transcript: the history and thread-replies calls, their cursor paging and
timestamp format, display-name resolution, chronological ordering, and the
optional filtering of this bot's own posts and Slack system events. It also reads
one message for capture, a message's permalink, and whether a person posted. It
reads on the async read client, awaiting each page in turn.

``SlackIncidentConversation`` writes to an incident's conversation on the async
write handle, which retries only rate-limited requests, and checks writability
on the async read client.

Both take the incident's ``ConversationReference``; a reference of another
system is refused as ``UNSUPPORTED_OPERATION`` before any call. Slack errors are
classified through the Slack vendor table (``classify_slack_error``): the codes
for a conversation the bot cannot write to become ``CONVERSATION_NOT_WRITABLE``,
and a code the table does not name propagates. A failure after a transcript's
first page (a later page, a thread, a name or identity lookup) is logged and the
read keeps what it has; the message and activity reads fail whole instead.
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import structlog
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient
from slack_sdk.web.async_slack_response import AsyncSlackResponse

from contracts.languages import MultilingualText
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.domain import (
    CapturedMessage,
    ConversationName,
    ConversationReference,
    Incident,
    MessageReference,
    MessageTag,
    TranscriptMessage,
    require_message_in,
)
from integrations.slack.client import (
    classify_slack_error,
    get_async_slack_web_client,
    get_async_slack_write_client,
)
from integrations.slack.settings import get_slack_settings

logger = structlog.get_logger()

# Slack system events that are channel plumbing, not incident conversation.
_SYSTEM_SUBTYPES = frozenset(
    {
        "bot_add",
        "bot_remove",
        "pinned_item",
        "unpinned_item",
        "group_join",
        "group_leave",
        "group_topic",
        "group_purpose",
        "group_name",
        "reminder_add",
        "tombstone",
    }
)


_MENTION = re.compile(r"<@(\w+)>")


class SlackIncidentTranscriptReader:
    """Read an incident conversation's start time, transcript, single messages and activity from Slack."""

    def __init__(self, client: AsyncWebClient) -> None:
        self._client = client

    async def conversation_started_at(self, conversation: ConversationReference) -> OperationResult[datetime | None]:
        """Return the channel's creation time; ``None`` when Slack gives none.

        A failed ``conversations.info`` call (a missing ``channels:read`` or
        ``groups:read`` scope, for one) is the classified result.
        """
        if conversation.system is not WorkplaceSystem.SLACK:
            return _transcript_unsupported(conversation)
        log = logger.bind(conversation_id=conversation.vendor_id)
        try:
            response = await self._client.conversations_info(channel=conversation.vendor_id)
        except SlackApiError as exc:
            return _transcript_failure(exc, "incident_transcript_conversation_info_failed", log)
        created = (response.get("channel") or {}).get("created")
        try:
            return OperationResult.success(None if created is None else datetime.fromtimestamp(float(created), tz=UTC))
        except TypeError, ValueError:
            return OperationResult.success(None)

    async def read_transcript(
        self,
        conversation: ConversationReference,
        *,
        since: datetime,
        limit: int,
        exclude_own_and_system_messages: bool = False,
    ) -> OperationResult[Sequence[TranscriptMessage]]:
        """Return the channel's messages since ``since``, thread replies included, oldest first.

        Decisive facts often land in threads, so every message Slack reports
        replies for is expanded with them. ``limit`` caps the whole transcript
        and the newest messages are kept. A failed first history page is the
        classified result; a failed later page or thread is logged and skipped.
        """
        if conversation.system is not WorkplaceSystem.SLACK:
            return _transcript_unsupported(conversation)
        conversation_id = conversation.vendor_id
        log = logger.bind(conversation_id=conversation_id)
        try:
            top_level = await self._read_history(conversation_id, since=since, limit=limit, log=log)
        except SlackApiError as exc:
            return _transcript_failure(exc, "incident_transcript_history_fetch_failed", log)

        replies = await self._read_thread_replies(conversation_id, top_level, limit, log)
        raw_messages = _merge_chronologically(top_level, replies)[-limit:]

        name_cache: dict[str, str] = {}
        messages: list[TranscriptMessage] = []
        identity = await self._resolve_self_identity(log) if exclude_own_and_system_messages else {}
        skipped = 0

        for raw in raw_messages:
            text = (raw.get("text") or "").strip()
            user_id = raw.get("user")
            if not text or not (user_id or raw.get("bot_id")):
                continue
            if exclude_own_and_system_messages and _is_channel_event(raw):
                # "set the channel topic", joins/leaves and similar system events
                # are channel plumbing, never incident facts.
                skipped += 1
                continue
            # Webhook and alerting posts carry only a bot id; they are named
            # from their bot fields rather than looked up as a user.
            author = await self._resolve_display_name(user_id, name_cache, log) if user_id else _bot_name(raw)
            if _is_own_message(raw, author, identity):
                # This bot's own posts (topic changes, hangout links, "an incident
                # report has been created at...") are scaffolding. Other bots are
                # kept: an alerting bot's message is often the first real event.
                skipped += 1
                continue
            messages.append(
                TranscriptMessage(author=author, text=text, posted_at=_posted_at(raw.get("ts")), is_bot=_is_bot_post(raw))
            )

        log.info(
            "incident_transcript_history_fetched",
            raw_count=len(raw_messages),
            kept_count=len(messages),
            skipped_own_and_system_messages=skipped,
        )
        return OperationResult.success(messages)

    async def read_message(self, conversation: ConversationReference, message_id: str) -> OperationResult[CapturedMessage]:
        """Read the exact message through ``reactions.get``, its permalink, and the profiles its text names.

        ``reactions.get`` answers a thread reply itself, which the history does not hold.
        """
        if conversation.system is not WorkplaceSystem.SLACK:
            return _transcript_unsupported(conversation)
        log = logger.bind(conversation_id=conversation.vendor_id, message_id=message_id)
        try:
            response = await self._client.reactions_get(channel=conversation.vendor_id, timestamp=message_id)
            raw: Mapping[str, Any] = response.get("message") or {}
            posted_at = slack_message_posted_at(message_id)
            if response.get("type") != "message" or raw.get("ts") != message_id or posted_at is None:
                log.warning("incident_message_not_found")
                return OperationResult.error(OperationStatus.NOT_FOUND, "Slack did not return the message", ErrorCode.NOT_FOUND)
            link = await self._permalink(conversation.vendor_id, message_id)
            profiles: dict[str, Mapping[str, Any]] = {}
            user_id = raw.get("user")
            author = (await self._profile(user_id, profiles)).get("real_name") or user_id if user_id else _bot_name(raw)
            text = await self._with_display_names(_message_text(raw), profiles)
        except SlackApiError as exc:
            return _transcript_failure(exc, "incident_message_read_failed", log)
        if not link:
            return _no_permalink(log)
        reference = MessageReference(
            system=WorkplaceSystem.SLACK,
            tenant=conversation.tenant,
            conversation_id=conversation.vendor_id,
            message_id=message_id,
            url=link,
        )
        return OperationResult.success(CapturedMessage(author=str(author), text=text, posted_at=posted_at, reference=reference))

    async def read_permalink(self, conversation: ConversationReference, message_id: str) -> OperationResult[str]:
        """Return the message's ``chat.getPermalink`` link."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _transcript_unsupported(conversation)
        log = logger.bind(conversation_id=conversation.vendor_id, message_id=message_id)
        try:
            link = await self._permalink(conversation.vendor_id, message_id)
        except SlackApiError as exc:
            return _transcript_failure(exc, "incident_message_permalink_failed", log)
        return OperationResult.success(link) if link else _no_permalink(log)

    async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
        """Page through the channel's history until a person's message; threads and names are not read."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _transcript_unsupported(conversation)
        log = logger.bind(conversation_id=conversation.vendor_id)
        arguments: dict[str, Any] = {"channel": conversation.vendor_id, "oldest": f"{since.timestamp():.6f}"}
        while True:
            try:
                response = await self._client.conversations_history(**arguments)
            except SlackApiError as exc:
                return _transcript_failure(exc, "incident_conversation_activity_read_failed", log)
            if any(_is_from_a_person(raw) for raw in response.get("messages") or []):
                return OperationResult.success(True)
            cursor = _next_cursor(response)
            if not cursor:
                return OperationResult.success(False)
            arguments["cursor"] = cursor

    async def _permalink(self, conversation_id: str, message_id: str) -> str:
        """Return the message's link, ``""`` when the answer holds none."""
        response = await self._client.chat_getPermalink(channel=conversation_id, message_ts=message_id)
        return str(response.get("permalink") or "")

    async def _profile(self, user_id: str, profiles: dict[str, Mapping[str, Any]]) -> Mapping[str, Any]:
        """Return the user's profile, read once per ``profiles``."""
        if user_id not in profiles:
            profiles[user_id] = (await self._client.users_profile_get(user=user_id)).get("profile") or {}
        return profiles[user_id]

    async def _with_display_names(self, text: str, profiles: dict[str, Mapping[str, Any]]) -> str:
        """Return ``text`` with each mention written as the user's ``@`` display name."""
        names = {
            user_id: f"@{(await self._profile(user_id, profiles)).get('display_name') or ''}"
            for user_id in dict.fromkeys(_MENTION.findall(text))
        }
        return _MENTION.sub(lambda match: names[match[1]], text)

    async def _read_history(
        self,
        conversation_id: str,
        *,
        since: datetime,
        limit: int,
        log: structlog.stdlib.BoundLogger,
    ) -> list[Mapping[str, Any]]:
        """Return up to ``limit`` top-level messages since ``since``, oldest first.

        Follows Slack's cursor across pages. The first page's failure is raised
        for the caller to classify; a later page's classified failure keeps what was read.
        """
        newest_first: list[Mapping[str, Any]] = []
        cursor = ""
        while len(newest_first) < limit:
            kwargs: dict[str, Any] = {
                "channel": conversation_id,
                "limit": limit - len(newest_first),
                "oldest": f"{since.timestamp():.6f}",
            }
            if cursor:
                kwargs["cursor"] = cursor
            try:
                response = await self._client.conversations_history(**kwargs)
            except SlackApiError as exc:
                if not cursor:
                    raise
                _raise_if_unclassified(exc)
                log.warning("incident_transcript_history_page_failed", error=str(exc), read_so_far=len(newest_first))
                break
            newest_first.extend(response.get("messages") or [])
            cursor = _next_cursor(response)
            if not cursor:
                break
        # conversations_history returns newest-first; the transcript is chronological.
        return list(reversed(newest_first[:limit]))

    async def _read_thread_replies(
        self,
        conversation_id: str,
        top_level: Sequence[Mapping[str, Any]],
        limit: int,
        log: structlog.stdlib.BoundLogger,
    ) -> list[Mapping[str, Any]]:
        """Return the replies of every threaded top-level message, without the parents.

        A thread whose replies fail with a classified Slack error is logged and skipped.
        """
        replies: list[Mapping[str, Any]] = []
        for parent in top_level:
            thread_ts = parent.get("ts")
            if not thread_ts or not parent.get("reply_count"):
                continue
            cursor = ""
            try:
                while True:
                    kwargs: dict[str, Any] = {"channel": conversation_id, "ts": thread_ts, "limit": limit}
                    if cursor:
                        kwargs["cursor"] = cursor
                    response = await self._client.conversations_replies(**kwargs)
                    # Slack repeats the parent as the first message of every thread read.
                    replies.extend(m for m in response.get("messages") or [] if m.get("ts") != thread_ts)
                    cursor = _next_cursor(response)
                    if not cursor:
                        break
            except SlackApiError as exc:
                _raise_if_unclassified(exc)
                log.warning("incident_transcript_replies_fetch_failed", thread_ts=thread_ts, error=str(exc))
        return replies

    async def _resolve_self_identity(self, log: structlog.stdlib.BoundLogger) -> dict[str, str]:
        """Return this bot's own ``user_id``, ``bot_id`` and name from ``auth.test``.

        Matching on the user id alone proved unreliable -- depending on how a
        message was posted it may carry only a ``bot_id``, or a display name that
        differs from the authenticated user. All three signals are collected so
        ``_is_own_message`` can match on any of them. Returns an empty mapping if
        the lookup fails with a classified Slack error, which disables the filter
        rather than failing the read.
        """
        try:
            response = await self._client.auth_test()
        except SlackApiError as exc:
            _raise_if_unclassified(exc)
            log.warning("incident_transcript_auth_test_failed", error=str(exc))
            return {}

        identity = {
            "user_id": str(response.get("user_id") or ""),
            "bot_id": str(response.get("bot_id") or ""),
            "name": _normalize_name(str(response.get("user") or "")),
        }
        log.info("incident_transcript_self_identity", **identity)
        return identity

    async def _resolve_display_name(
        self,
        user_id: str,
        cache: dict[str, str],
        log: structlog.stdlib.BoundLogger,
    ) -> str:
        """Resolve a Slack user's display name, caching lookups; fall back to the id."""
        if user_id in cache:
            return cache[user_id]

        name = user_id
        try:
            user: Mapping[str, Any] = (await self._client.users_info(user=user_id)).get("user") or {}
            profile: Mapping[str, Any] = user.get("profile") or {}
            name = profile.get("display_name") or profile.get("real_name") or user.get("real_name") or user_id
        except SlackApiError as exc:
            _raise_if_unclassified(exc)
            log.warning("incident_transcript_user_lookup_failed", user_id=user_id, error=str(exc))

        cache[user_id] = name
        return name


def slack_message_posted_at(message_id: str) -> datetime | None:
    """Return when the Slack message of this id (its ``ts``) was posted, to the microsecond; ``None`` when malformed."""
    return _posted_at(message_id)


def build_incident_transcript_reader() -> SlackIncidentTranscriptReader:
    """Build the adapter on the bot's async read client."""
    return SlackIncidentTranscriptReader(get_async_slack_web_client())


# Slack answers an invite of someone already there, or of the bot itself, with an
# error; for the incident the invite is done.
_INVITE_DONE = frozenset({"already_in_channel", "cant_invite_self"})
_REMOVE_DONE = frozenset({"not_in_channel", "cant_kick_self"})
# A workspace preference, an Enterprise rule or the user's organisation keeps the account in.
_REMOVE_REFUSED = frozenset({"restricted_action", "enterprise_is_restricted", "leave_failed"})
_ARCHIVE_DONE = frozenset({"already_archived"})
# Slack refuses a bot's join of a private channel; for the incident the channel is not writable.
_JOIN_REFUSED = frozenset({"method_not_supported_for_channel_type"})
_CANVAS_DONE = frozenset({"channel_canvas_already_exists"})
_PIN_DONE = frozenset({"already_pinned"})
# Refusals Slack names for one message rather than the channel; the caller decides what follows.
_PIN_REFUSED = frozenset({"too_many_pins", "not_pinnable"})
_UPDATE_REFUSED = frozenset({"cant_update_message", "edit_window_closed"})
_HISTORY_PAGE = 100
# Slack's built-in assistant: a member of every channel with no bot flag, named only by its fixed id.
_SLACKBOT = "USLACKBOT"
_MEMBERS_PAGE = 200
_NO_USER = frozenset({"user_not_found"})
_NAME_TAKEN = "name_taken"
_PRIVATE_CONVERSATION_TYPE = "private_channel"
_OWN_CONVERSATION_TYPES = f"public_channel,{_PRIVATE_CONVERSATION_TYPE}"
_OWN_CONVERSATIONS_PAGE = 200
_CHANNEL_NAME_MAX = 80
_CHANNEL_NAME_REFUSED = re.compile(r"[^a-z0-9_-]+")


def slack_channel_name(name: ConversationName) -> str:
    """Render ``name`` under Slack's channel rules: lowercase letters, digits, ``-`` and ``_``, at most 80 characters.

    Accents are dropped and every other run of refused characters becomes one dash.
    The prefix and title are cut to fit before the attempt suffix, so every attempt
    keeps its number and stays distinct.
    """
    ascii_title = unicodedata.normalize("NFKD", name.title).encode("ascii", "ignore").decode("ascii").lower()
    slug = _CHANNEL_NAME_REFUSED.sub("-", ascii_title).strip("-")
    base = name.prefix + (f"-{slug}" if slug else "")
    if not name.suffix:
        return base[:_CHANNEL_NAME_MAX]
    return base[: _CHANNEL_NAME_MAX - len(name.suffix)].rstrip("-") + name.suffix


def slack_conversation_link(conversation: ConversationReference) -> str:
    """Return the link to a Slack conversation: its stored url, else Slack's deep link naming the workspace when there is one.

    Raises:
        ValueError: The conversation is not on Slack.
    """
    if conversation.system is not WorkplaceSystem.SLACK:
        raise ValueError(f"Slack cannot link a conversation on {conversation.system.value}")
    if conversation.url:
        return conversation.url
    tenant = get_slack_settings().tenant
    query = {"channel": conversation.vendor_id} | ({"team": tenant.team_id} if tenant and tenant.team_id else {})
    return f"https://slack.com/app_redirect?{urlencode(query)}"


def slack_conversation_label(incident: Incident) -> str:
    """Return the incident channel's name without its ``incident-`` prefix, derived from the title and declared day.

    Display only: the record stores no channel name, so this is the first
    candidate name, not a lookup of the channel's current one.
    """
    name = ConversationName(title=incident.title, opened_on=incident.declared_at.astimezone(UTC).date(), production=True)
    return slack_channel_name(name).removeprefix("incident-")


class SlackIncidentConversation:
    """Write to an incident's Slack channel and say whether the bot can.

    ``reads`` is the async bot client (``conversations.info``, ``users.conversations``,
    ``usergroups.users.list``, ``conversations.members``, ``users.info``); ``writes`` is the write handle, which retries only
    rate-limited requests, so a create or a post is never replayed after Slack may
    already have applied it. ``tenant`` is the configured Slack tenant id, which
    names the channels this adapter creates or finds; ``None`` when Slack has no
    tenant entry.
    """

    def __init__(self, reads: AsyncWebClient, writes: AsyncWebClient, *, tenant: str | None = None) -> None:
        self._reads = reads
        self._writes = writes
        self._tenant = tenant

    async def create(self, name: ConversationName, *, private: bool) -> OperationResult[ConversationReference]:
        """Create the channel named ``slack_channel_name(name)`` in one call; ``is_private`` only for a private one.

        ``name_taken`` is reported as ``CONVERSATION_NAME_TAKEN`` and logged at
        info: the caller tries its next name.
        """
        if self._tenant is None:
            return _slack_not_configured()
        channel_name = slack_channel_name(name)
        arguments: dict[str, Any] = {"name": channel_name}
        if private:
            arguments["is_private"] = True
        try:
            response = await self._writes.conversations_create(**arguments)
        except SlackApiError as exc:
            if exc.response.get("error") == _NAME_TAKEN:
                logger.info("incident_conversation_name_taken", name=channel_name)
                return OperationResult.permanent_error(
                    f"Slack channel name taken: {channel_name}", ErrorCode.CONVERSATION_NAME_TAKEN
                )
            return _named_failure("create", channel_name, exc)
        channel: Mapping[str, Any] = response.get("channel") or {}
        return OperationResult.success(
            ConversationReference(system=WorkplaceSystem.SLACK, tenant=self._tenant, vendor_id=str(channel.get("id")))
        )

    async def find_own(self, name: ConversationName, *, private: bool = False) -> OperationResult[ConversationReference | None]:
        """Page through the bot's non-archived channels, only the private ones when ``private``, for ``slack_channel_name(name)``."""
        if self._tenant is None:
            return _slack_not_configured()
        channel_name = slack_channel_name(name)
        types = _PRIVATE_CONVERSATION_TYPE if private else _OWN_CONVERSATION_TYPES
        cursor: str | None = None
        while True:
            try:
                response = await self._reads.users_conversations(
                    types=types, exclude_archived=True, limit=_OWN_CONVERSATIONS_PAGE, cursor=cursor
                )
            except SlackApiError as exc:
                return _named_failure("find_own", channel_name, exc)
            for channel in response.get("channels") or []:
                if channel.get("name") == channel_name:
                    return OperationResult.success(
                        ConversationReference(system=WorkplaceSystem.SLACK, tenant=self._tenant, vendor_id=str(channel["id"]))
                    )
            cursor = _next_cursor(response) or None
            if cursor is None:
                return OperationResult.success(None)

    async def post(
        self,
        conversation: ConversationReference,
        text: str | MultilingualText,
        *,
        blocks: Sequence[Mapping[str, object]] = (),
        thread: MessageReference | None = None,
        tag: MessageTag | None = None,
    ) -> OperationResult[MessageReference]:
        """Post ``text`` (with ``blocks`` when given) to the channel and return the message's reference (its ``ts``).

        A message in several languages is one Slack message, a line per language in order.
        A reply names its thread's ``ts``; a tag is message metadata, its kind the event type.
        """
        if thread is not None:
            require_message_in(conversation, thread)
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        plain = text.plain_text() if isinstance(text, MultilingualText) else text
        arguments: dict[str, Any] = {"channel": conversation.vendor_id, "text": plain}
        if blocks:
            arguments["blocks"] = list(blocks)
        if thread is not None:
            arguments["thread_ts"] = thread.message_id
        if tag is not None:
            arguments["metadata"] = {"event_type": tag.kind, "event_payload": {"incident_id": tag.incident_id}}
        try:
            response = await self._writes.chat_postMessage(**arguments)
        except SlackApiError as exc:
            return _conversation_failure("post", conversation, exc)
        return OperationResult.success(
            MessageReference(
                system=WorkplaceSystem.SLACK,
                tenant=conversation.tenant,
                conversation_id=str(response.get("channel") or conversation.vendor_id),
                message_id=str(response.get("ts")),
            )
        )

    async def update(
        self,
        message: MessageReference,
        text: str | MultilingualText,
        *,
        blocks: Sequence[Mapping[str, object]] = (),
    ) -> OperationResult[MessageReference]:
        """Edit the message with ``chat.update`` on the write handle; Slack keeps its metadata and gives new block ids."""
        if message.system is not WorkplaceSystem.SLACK:
            return _message_unsupported(message)
        plain = text.plain_text() if isinstance(text, MultilingualText) else text
        arguments: dict[str, Any] = {"channel": message.conversation_id, "ts": message.message_id, "text": plain}
        if blocks:
            arguments["blocks"] = list(blocks)
        try:
            await self._writes.chat_update(**arguments)
        except SlackApiError as exc:
            if exc.response.get("error") in _UPDATE_REFUSED:
                return _message_refused("update", message, exc)
            return _classified_failure("update", exc, conversation_id=message.conversation_id)
        return OperationResult.success(message)

    async def pin(self, message: MessageReference) -> OperationResult[None]:
        """Pin the message with ``pins.add`` (scope ``pins:write``); ``already_pinned`` counts as pinned."""
        if message.system is not WorkplaceSystem.SLACK:
            return _message_unsupported(message)
        try:
            await self._writes.pins_add(channel=message.conversation_id, timestamp=message.message_id)
        except SlackApiError as exc:
            code = exc.response.get("error")
            if code in _PIN_DONE:
                return OperationResult.success()
            if code in _PIN_REFUSED:
                return _message_refused("pin", message, exc)
            return _classified_failure("pin", exc, conversation_id=message.conversation_id)
        return OperationResult.success()

    async def find_own_message(
        self, conversation: ConversationReference, tag: MessageTag, *, max_messages: int
    ) -> OperationResult[MessageReference | None]:
        """Read the channel's history newest first, with metadata, for the bot's own message carrying ``tag``.

        The bot is known by ``auth.test``'s ``bot_id``: any app can post the same event type. An
        answer without one is ``INVALID_RESPONSE``, never a miss.
        """
        if max_messages < 1:
            raise ValueError("max_messages must be at least 1")
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            bot_id = str((await self._reads.auth_test()).get("bot_id") or "")
        except SlackApiError as exc:
            return _conversation_failure("find_own_message", conversation, exc)
        if not bot_id:
            # Without the bot's id no message can be told apart as its own: a miss would let the caller post twice.
            logger.warning(
                "incident_conversation_find_own_message_failed", conversation_id=conversation.vendor_id, reason="no_bot_id"
            )
            return OperationResult.permanent_error("Slack auth.test returned no bot_id", ErrorCode.INVALID_RESPONSE)
        arguments: dict[str, Any] = {
            "channel": conversation.vendor_id,
            "include_all_metadata": True,
            "limit": min(max_messages, _HISTORY_PAGE),
        }
        read = 0
        while read < max_messages:
            try:
                response = await self._reads.conversations_history(**arguments)
            except SlackApiError as exc:
                return _conversation_failure("find_own_message", conversation, exc)
            for raw in response.get("messages") or []:
                read += 1
                if read > max_messages:
                    break
                if raw.get("bot_id") == bot_id and _carries(raw, tag):
                    return OperationResult.success(
                        MessageReference(
                            system=WorkplaceSystem.SLACK,
                            tenant=conversation.tenant,
                            conversation_id=conversation.vendor_id,
                            message_id=str(raw.get("ts")),
                        )
                    )
            cursor = _next_cursor(response)
            if not cursor:
                break
            arguments["cursor"] = cursor
        return OperationResult.success(None)

    async def set_purpose(self, conversation: ConversationReference, text: str) -> OperationResult[None]:
        """Set the channel's purpose to ``text``."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            await self._writes.conversations_setPurpose(channel=conversation.vendor_id, purpose=text)
        except SlackApiError as exc:
            return _conversation_failure("set_purpose", conversation, exc)
        return OperationResult.success()

    async def set_topic(self, conversation: ConversationReference, text: str) -> OperationResult[None]:
        """Set the channel's topic to ``text``."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            await self._writes.conversations_setTopic(channel=conversation.vendor_id, topic=text)
        except SlackApiError as exc:
            return _conversation_failure("set_topic", conversation, exc)
        return OperationResult.success()

    async def create_canvas(self, conversation: ConversationReference, markdown: str) -> OperationResult[None]:
        """Create the channel canvas from ``markdown``; a channel that has one counts as done."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            await self._writes.conversations_canvases_create(
                channel_id=conversation.vendor_id, document_content={"type": "markdown", "markdown": markdown}
            )
        except SlackApiError as exc:
            if exc.response.get("error") in _CANVAS_DONE:
                return OperationResult.success()
            return _conversation_failure("create_canvas", conversation, exc)
        return OperationResult.success()

    async def group_members(self, conversation: ConversationReference, group_id: str) -> OperationResult[tuple[str, ...]]:
        """Read the user group's member ids on the read client."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            response = await self._reads.usergroups_users_list(usergroup=group_id)
        except SlackApiError as exc:
            return _conversation_failure("group_members", conversation, exc)
        return OperationResult.success(tuple(str(user) for user in response.get("users") or []))

    async def account_ids_for(
        self, conversation: ConversationReference, emails: Sequence[str]
    ) -> OperationResult[tuple[str, ...]]:
        """Look each email up on the read client; an email with no Slack user is skipped."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        account_ids: list[str] = []
        skipped = 0
        for email in emails:
            try:
                response = await self._reads.users_lookupByEmail(email=email)
            except SlackApiError as exc:
                if exc.response.get("error") == "users_not_found":
                    skipped += 1
                    continue
                return _conversation_failure("account_ids_for", conversation, exc)
            account_ids.append(str((response.get("user") or {}).get("id")))
        if skipped:
            logger.info("incident_conversation_accounts_not_found", conversation_id=conversation.vendor_id, count=skipped)
        return OperationResult.success(tuple(account_ids))

    async def members(self, conversation: ConversationReference) -> OperationResult[tuple[str, ...]]:
        """Page through ``conversations.members``, then keep the human, active accounts by ``users.info``.

        Bots (``is_bot``), app users (``is_app_user``), deactivated accounts (``deleted``)
        and Slackbot are left out; a member Slack no longer knows is left out too.
        """
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        member_ids: list[str] = []
        cursor: str | None = None
        while True:
            try:
                response = await self._reads.conversations_members(
                    channel=conversation.vendor_id, limit=_MEMBERS_PAGE, cursor=cursor
                )
            except SlackApiError as exc:
                return _conversation_failure("members", conversation, exc)
            member_ids.extend(str(member) for member in response.get("members") or [])
            cursor = _next_cursor(response) or None
            if cursor is None:
                break
        people: list[str] = []
        for account_id in dict.fromkeys(member_ids):
            if account_id == _SLACKBOT:
                continue
            user = await self._user(conversation, account_id)
            if isinstance(user, OperationResult):
                return user
            if user and not (user.get("is_bot") or user.get("is_app_user") or user.get("deleted")):
                people.append(account_id)
        return OperationResult.success(tuple(people))

    async def account_emails(
        self, conversation: ConversationReference, account_ids: Sequence[str]
    ) -> OperationResult[Mapping[str, str | None]]:
        """Read each account's profile email by ``users.info``; no email or no such user is ``None``."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        emails: dict[str, str | None] = {}
        for account_id in account_ids:
            user = await self._user(conversation, account_id)
            if isinstance(user, OperationResult):
                return user
            profile: Mapping[str, Any] = (user or {}).get("profile") or {}
            email = profile.get("email")
            emails[account_id] = email if isinstance(email, str) and email.strip() else None
        return OperationResult.success(emails)

    async def _user(
        self, conversation: ConversationReference, account_id: str
    ) -> Mapping[str, Any] | None | OperationResult[Any]:
        """The ``users.info`` user object; ``None`` for a user Slack does not know, a result for a failure."""
        try:
            response = await self._reads.users_info(user=account_id)
        except SlackApiError as exc:
            if exc.response.get("error") in _NO_USER:
                return None
            return _conversation_failure("users_info", conversation, exc)
        user: Mapping[str, Any] = response.get("user") or {}
        return user

    async def add_bookmark(self, conversation: ConversationReference, title: str, link: str) -> OperationResult[None]:
        """Add a link bookmark titled ``title`` to the channel."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            await self._writes.bookmarks_add(channel_id=conversation.vendor_id, title=title, type="link", link=link)
        except SlackApiError as exc:
            return _conversation_failure("add_bookmark", conversation, exc)
        return OperationResult.success()

    async def invite(self, conversation: ConversationReference, account_ids: Sequence[str]) -> OperationResult[None]:
        """Invite the Slack accounts in one call; members already there and the bot itself count as invited.

        ``force`` lets the other accounts in when one of them cannot be invited.
        No accounts makes no call.
        """
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        if not account_ids:
            return OperationResult.success()
        try:
            await self._writes.conversations_invite(channel=conversation.vendor_id, users=list(account_ids), force=True)
        except SlackApiError as exc:
            if exc.response.get("error") in _INVITE_DONE:
                return OperationResult.success()
            return _conversation_failure("invite", conversation, exc)
        return OperationResult.success()

    async def remove(self, conversation: ConversationReference, account_id: str) -> OperationResult[None]:
        """Remove the Slack account from the channel (``conversations.kick``); one not in it, or the bot, counts as removed.

        A workspace that restricts removals answers a failure the caller reports; nothing is retried.
        """
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            await self._writes.conversations_kick(channel=conversation.vendor_id, user=account_id)
        except SlackApiError as exc:
            code = exc.response.get("error")
            if code in _REMOVE_DONE:
                return OperationResult.success()
            if code in _REMOVE_REFUSED:
                logger.warning("incident_conversation_remove_refused", conversation_id=conversation.vendor_id, slack_error=code)
                return OperationResult.permanent_error(f"Slack remove refused: {code}", ErrorCode.CONVERSATION_NOT_WRITABLE)
            return _conversation_failure("remove", conversation, exc)
        return OperationResult.success()

    async def archive(self, conversation: ConversationReference) -> OperationResult[None]:
        """Archive the channel; a channel already archived counts as archived."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            await self._writes.conversations_archive(channel=conversation.vendor_id)
        except SlackApiError as exc:
            if exc.response.get("error") in _ARCHIVE_DONE:
                return OperationResult.success()
            return _conversation_failure("archive", conversation, exc)
        return OperationResult.success()

    async def join(self, conversation: ConversationReference) -> OperationResult[None]:
        """Join the channel unless the bot is already a member; an archived or unjoinable channel is not writable.

        ``conversations.info`` is read first because Slack refuses
        ``conversations.join`` on a private channel even when the bot is a member.
        """
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            response = await self._reads.conversations_info(channel=conversation.vendor_id)
        except SlackApiError as exc:
            return _conversation_failure("join", conversation, exc)
        channel: Mapping[str, Any] = response.get("channel") or {}
        if channel.get("is_archived"):
            return _conversation_not_writable("join", conversation, "is_archived")
        if channel.get("is_member") is True:
            return OperationResult.success()
        try:
            await self._writes.conversations_join(channel=conversation.vendor_id)
        except SlackApiError as exc:
            if exc.response.get("error") in _JOIN_REFUSED:
                return _conversation_not_writable("join", conversation, str(exc.response.get("error")))
            return _conversation_failure("join", conversation, exc)
        return OperationResult.success()

    async def purpose(self, conversation: ConversationReference) -> OperationResult[str]:
        """Return the channel's purpose text; an empty string when it has none."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            response = await self._reads.conversations_info(channel=conversation.vendor_id)
        except SlackApiError as exc:
            return _conversation_failure("purpose", conversation, exc)
        channel: Mapping[str, Any] = response.get("channel") or {}
        return OperationResult.success(str((channel.get("purpose") or {}).get("value") or ""))

    async def is_writable(self, conversation: ConversationReference) -> OperationResult[bool]:
        """Say whether the bot can write to the channel: not archived and a member. Never joins."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            response = await self._reads.conversations_info(channel=conversation.vendor_id)
        except SlackApiError as exc:
            return _conversation_failure("is_writable", conversation, exc)
        channel: Mapping[str, Any] = response.get("channel") or {}
        return OperationResult.success(not channel.get("is_archived") and channel.get("is_member") is True)

    async def is_private(self, conversation: ConversationReference) -> OperationResult[bool]:
        """Say whether the channel is private, from ``conversations.info``; an answer that does not say is INVALID_RESPONSE."""
        if conversation.system is not WorkplaceSystem.SLACK:
            return _conversation_unsupported(conversation)
        try:
            response = await self._reads.conversations_info(channel=conversation.vendor_id)
        except SlackApiError as exc:
            return _conversation_failure("is_private", conversation, exc)
        channel: Mapping[str, Any] = response.get("channel") or {}
        private = channel.get("is_private")
        if not isinstance(private, bool):
            return OperationResult.permanent_error("Slack did not say whether the channel is private", ErrorCode.INVALID_RESPONSE)
        return OperationResult.success(private)


def build_incident_conversation() -> SlackIncidentConversation:
    """Build the adapter on the bot's async read client, its rate-limit-only write handle and the Slack tenant id."""
    tenant = get_slack_settings().tenant
    return SlackIncidentConversation(
        get_async_slack_web_client(),
        get_async_slack_write_client(),
        tenant=tenant.tenant_id if tenant is not None else None,
    )


def _conversation_unsupported[T](conversation: ConversationReference) -> OperationResult[T]:
    logger.warning("incident_conversation_system_unsupported", system=conversation.system.value)
    return OperationResult.permanent_error(
        f"Slack cannot reach a conversation on {conversation.system.value}", ErrorCode.UNSUPPORTED_OPERATION
    )


def _carries(raw: Mapping[str, Any], tag: MessageTag) -> bool:
    """Whether a history message's metadata is ``tag``'s event type and incident."""
    metadata = raw.get("metadata") or {}
    payload = metadata.get("event_payload") or {}
    return metadata.get("event_type") == tag.kind and payload.get("incident_id") == tag.incident_id


def _message_unsupported[T](message: MessageReference) -> OperationResult[T]:
    logger.warning("incident_conversation_system_unsupported", system=message.system.value)
    return OperationResult.permanent_error(
        f"Slack cannot reach a message on {message.system.value}", ErrorCode.UNSUPPORTED_OPERATION
    )


def _message_refused[T](operation: str, message: MessageReference, exc: SlackApiError) -> OperationResult[T]:
    """A refusal Slack names for one message: reported with Slack's code, never raised."""
    code = str(exc.response.get("error"))
    logger.warning(f"incident_conversation_{operation}_failed", conversation_id=message.conversation_id, slack_error=code)
    return OperationResult.permanent_error(f"Slack {operation} failed: {code}", code)


def _conversation_failure[T](operation: str, conversation: ConversationReference, exc: SlackApiError) -> OperationResult[T]:
    """Classify a Slack error on ``operation``; a code the Slack table does not name propagates."""
    return _classified_failure(operation, exc, conversation_id=conversation.vendor_id)


def _conversation_not_writable[T](operation: str, conversation: ConversationReference, code: str) -> OperationResult[T]:
    """A refusal Slack's error table does not classify as not writable, or one read from ``conversations.info``."""
    logger.warning(f"incident_conversation_{operation}_failed", conversation_id=conversation.vendor_id, slack_error=code)
    return OperationResult.permanent_error(f"Slack {operation} failed: {code}", ErrorCode.CONVERSATION_NOT_WRITABLE)


def _named_failure[T](operation: str, name: str, exc: SlackApiError) -> OperationResult[T]:
    """Classify a Slack error on ``operation`` for the channel name ``name``; an unnamed code propagates."""
    return _classified_failure(operation, exc, name=name)


def _classified_failure[T](operation: str, exc: SlackApiError, **context: str) -> OperationResult[T]:
    status, code, retry_after = classify_slack_error(exc)
    logger.warning(f"incident_conversation_{operation}_failed", **context, slack_error=code, status=status.value)
    not_writable = code in get_slack_settings().not_writable_errors
    return OperationResult(
        status=status,
        message=f"Slack {operation} failed: {code}",
        error_code=ErrorCode.CONVERSATION_NOT_WRITABLE if not_writable else code,
        retry_after=retry_after,
        cause=exc,
    )


def _slack_not_configured[T]() -> OperationResult[T]:
    return OperationResult.permanent_error("slack.tenant is not configured", ErrorCode.CONFIG_NOT_CONFIGURED)


def _raise_if_unclassified(exc: SlackApiError) -> None:
    """Re-raise a Slack error whose code the Slack table does not name; a classified one is only logged by the caller."""
    classify_slack_error(exc)


def _transcript_unsupported[T](conversation: ConversationReference) -> OperationResult[T]:
    logger.warning("incident_transcript_system_unsupported", system=conversation.system.value)
    return OperationResult.permanent_error(
        f"Slack cannot read a conversation on {conversation.system.value}", ErrorCode.UNSUPPORTED_OPERATION
    )


def _transcript_failure[T](exc: SlackApiError, event: str, log: structlog.stdlib.BoundLogger) -> OperationResult[T]:
    """Classify a failed transcript read; a code the Slack table does not name propagates."""
    status, code, retry_after = classify_slack_error(exc)
    log.warning(event, error=str(exc), slack_error=code, status=status.value)
    return OperationResult(
        status=status,
        message=f"Slack transcript read failed: {code}",
        error_code=code,
        retry_after=retry_after,
        cause=exc,
    )


def _no_permalink[T](log: structlog.stdlib.BoundLogger) -> OperationResult[T]:
    log.warning("incident_message_permalink_missing")
    return OperationResult.permanent_error("Slack returned no permalink for the message", ErrorCode.INVALID_RESPONSE)


def _is_own_message(raw: Mapping[str, Any], author: str, identity: dict[str, str]) -> bool:
    """Whether a message was posted by this bot, matched on any known signal."""
    if not identity:
        return False
    if identity.get("user_id") and raw.get("user") == identity["user_id"]:
        return True
    if identity.get("bot_id") and raw.get("bot_id") == identity["bot_id"]:
        return True
    # Display name is the last resort: it catches posts made under an identity
    # auth_test does not report, which is how bot messages slipped through.
    own_name = identity.get("name")
    return bool(own_name) and _normalize_name(author) == own_name


def _is_channel_event(raw: Mapping[str, Any]) -> bool:
    """Whether a message is a Slack system event rather than someone talking."""
    subtype = str(raw.get("subtype") or "")
    return subtype.startswith("channel_") or subtype in _SYSTEM_SUBTYPES


def _is_bot_post(raw: Mapping[str, Any]) -> bool:
    """Whether a bot or an integration posted the message rather than a person."""
    return bool(raw.get("bot_id")) or raw.get("subtype") == "bot_message"


def _is_from_a_person(raw: Mapping[str, Any]) -> bool:
    """Whether a user, neither a bot nor Slack itself, posted the message."""
    return bool(raw.get("user")) and not _is_bot_post(raw) and not _is_channel_event(raw)


def _message_text(raw: Mapping[str, Any]) -> str:
    """Return a message's text followed by its forwarded messages, then by its first file's link."""
    text = str(raw.get("text") or "")
    for attachment in raw.get("attachments") or []:
        fallback = attachment.get("fallback")
        if fallback:
            text += "\nForwarded Message: " + fallback.replace("```", "")
    image = next((file.get("url_private") for file in (raw.get("files") or [])[:1]), None)
    if image:
        text += ("\n" if text else "") + f"Image: {image}"
    return text


def _bot_name(raw: Mapping[str, Any]) -> str:
    """Name a user-less bot post by its username, then its bot profile name, then its bot id."""
    profile: Mapping[str, Any] = raw.get("bot_profile") or {}
    return str(raw.get("username") or profile.get("name") or raw.get("bot_id"))


def _normalize_name(name: str) -> str:
    """Reduce a Slack name to a comparable form (``SRE Dev`` -> ``sredev``)."""
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def _next_cursor(response: AsyncSlackResponse | Mapping[str, Any]) -> str:
    """Return the cursor of the next page, or ``""`` when this was the last one."""
    return str((response.get("response_metadata") or {}).get("next_cursor") or "")


def _merge_chronologically(
    top_level: Sequence[Mapping[str, Any]], replies: Sequence[Mapping[str, Any]]
) -> list[Mapping[str, Any]]:
    """Interleave replies with the top-level messages by time, each ``ts`` once.

    A reply broadcast to the channel is in both lists and is kept once. A
    top-level message with an unreadable time stays right after the message
    before it, so it never jumps to the start or end of the transcript.
    """
    seen = {str(raw.get("ts")) for raw in top_level if raw.get("ts")}
    keyed: list[tuple[float, int, Mapping[str, Any]]] = []
    previous = float("-inf")
    for position, raw in enumerate(top_level):
        posted_at = _posted_at(raw.get("ts"))
        previous = posted_at.timestamp() if posted_at else previous
        keyed.append((previous, position, raw))
    for position, raw in enumerate(replies, start=len(top_level)):
        posted_at = _posted_at(raw.get("ts"))
        if posted_at is None or str(raw.get("ts")) in seen:
            continue
        seen.add(str(raw.get("ts")))
        keyed.append((posted_at.timestamp(), position, raw))
    return [raw for _, _, raw in sorted(keyed, key=lambda item: (item[0], item[1]))]


def _posted_at(raw_ts: Any) -> datetime | None:
    """Convert a Slack ``ts`` to an aware UTC datetime; ``None`` when missing or malformed."""
    try:
        return datetime.fromtimestamp(float(raw_ts), tz=UTC)
    except TypeError, ValueError:
        return None
