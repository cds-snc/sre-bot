"""The handover post: at each handover of a rotation with a post block, who holds the shift is posted in its channel.

A leased interval job runs ``HandoverAnnouncer.run`` every few minutes on one replica at a time
(decisions/reliability.md). Each run computes, for every rotation whose post is enabled, the shift in
progress from the rotation's own zone, so the post follows the local handover time across daylight
saving and any ``weeks_per_shift``. A shift that started within the grace window is posted once,
claimed by rotation and shift start date, so two replicas or two ticks never post it twice. A
handover missed for longer than the grace is skipped: the usergroup and the rotations view still name
the person.

The post reads the lookup the usergroup sync reads, so it names the same person, marks a swapped
shift without a reason, and names who is next. It is in every language of the channel, one line each
(decisions/languages.md). A channel the bot cannot post in is told once in the failure notice channel,
mentioning the configured group, instead of only being logged.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

import structlog

from capabilities.oncall.domain import (
    ROTATIONS,
    HandoverPost,
    Rotation,
    Schedule,
    ScheduleReference,
    Shift,
    shift_at,
    shift_day,
)
from capabilities.oncall.interfaces import ConversationPoster, PostClaims
from capabilities.oncall.service.messages import DOMAIN, Say, date_token, day_token, hours_text, mention
from contracts.i18n.translator import Translator
from contracts.languages import MultilingualText
from contracts.operations import ErrorCode, OperationResult, OperationStatus

logger = structlog.get_logger()

type Clock = Callable[[], datetime]


class ScheduleReader(Protocol):
    """The one lookup call the announcer makes; ``OnCallLookup`` satisfies it."""

    async def get_schedule(self, reference: ScheduleReference, *, horizon_weeks: int = 12) -> OperationResult[Schedule]:
        """Return the schedule with the active shift and those starting within ``horizon_weeks``."""
        ...


@dataclass(frozen=True)
class HandoverPolicy:
    """How late a handover may still be posted, and who is told when a post cannot be delivered."""

    grace: timedelta
    failure_channel: str | None = None
    failure_group: str | None = None


@dataclass(frozen=True)
class PostWording:
    """The catalogue, and the languages of a channel in their order."""

    translator: Translator
    languages: Callable[[str], Sequence[str]]

    def text(self, channel_id: str, line: Callable[[Say], str]) -> str:
        """``line`` rendered in each of the channel's languages, one per line."""

        def in_language(language: str) -> str:
            def say(key: str, **variables: str) -> str:
                return self.translator.translate(f"{DOMAIN}.{key}", language, **variables)

            return line(say)

        return MultilingualText.of(tuple(self.languages(channel_id)), in_language).plain_text()


class HandoverAnnouncer:
    """Posts each enabled rotation's handover once, within the grace window."""

    def __init__(
        self,
        posts: Mapping[str, HandoverPost],
        *,
        lookup: ScheduleReader,
        poster: ConversationPoster,
        claims: PostClaims,
        wording: PostWording,
        policy: HandoverPolicy,
        clock: Clock,
    ) -> None:
        self._posts = posts
        self._lookup = lookup
        self._poster = poster
        self._claims = claims
        self._wording = wording
        self._policy = policy
        self._clock = clock

    async def run(self) -> None:
        """Post every enabled rotation's handover that is due and not yet posted."""
        for handle in sorted(self._posts):
            post = self._posts[handle]
            if post.enabled:
                await self._announce(handle, post)

    async def _announce(self, handle: str, post: HandoverPost) -> None:
        read = await self._lookup.get_schedule(ScheduleReference(ROTATIONS, handle))
        if not read.is_success or read.data is None:
            logger.warning("oncall_handover_post_lookup_failed", rotation=handle, status=read.status, error_code=read.error_code)
            return
        schedule = read.data
        rotation = schedule.rotations[0]
        now = self._clock()
        shift = shift_at(rotation, now)
        if now - shift.start >= self._policy.grace:
            return
        day = shift_day(rotation, shift).isoformat()
        key = f"oncall:handover_post:{handle}:{day}"
        token = await self._claims.claim(key)
        if token is None:
            return
        text = self._handover_text(post.channel_id, schedule, rotation, shift, now)
        posted = await self._poster.post(post.channel_id, text)
        if posted.is_success:
            await self._claims.complete(key, token)
            logger.info("oncall_handover_posted", rotation=handle, shift=day)
            return
        if posted.status is OperationStatus.TRANSIENT_ERROR and posted.error_code == ErrorCode.RATE_LIMITED:
            # Slack refused before posting, so the next tick within the grace window tries again.
            await self._claims.release(key, token)
            logger.info("oncall_handover_post_retry", rotation=handle, shift=day, error_code=posted.error_code)
            return
        await self._claims.complete(key, token)
        if posted.status is OperationStatus.TRANSIENT_ERROR:
            # The post may have landed; it is not repeated, so it never appears twice.
            logger.warning("oncall_handover_post_uncertain", rotation=handle, shift=day, error_code=posted.error_code)
            return
        logger.warning(
            "oncall_handover_post_refused", rotation=handle, shift=day, channel=post.channel_id, error_code=posted.error_code
        )
        await self._tell_admins(handle, schedule.name, post.channel_id)

    def _handover_text(self, channel_id: str, schedule: Schedule, rotation: Rotation, shift: Shift, now: datetime) -> str:
        parts = [part for part in schedule.shifts if shift.start <= part.start < shift.end]
        holder = next((part for part in parts if part.start <= now < part.end), parts[0] if parts else shift)
        following = next((part for part in schedule.shifts if part.start >= shift.end), None)

        def line(say: Say) -> str:
            text = say(
                "post.handover",
                rotation=schedule.name,
                person=mention(holder.person),
                start=date_token(shift.start),
                end=date_token(shift.end),
                swapped=say("post.swapped") if holder.swapped_from is not None else "",
            )
            hours = hours_text(rotation, holder, say)
            if hours is not None:
                text += say("post.hours", hours=hours)
            if following is not None:
                text += say(
                    "post.next",
                    person=mention(following.person),
                    start=day_token(following.start),
                    swapped=say("post.swapped") if following.swapped_from is not None else "",
                )
            return text

        return self._wording.text(channel_id, line)

    async def _tell_admins(self, handle: str, name: str, channel_id: str) -> None:
        notice_channel = self._policy.failure_channel
        if not notice_channel:
            return
        group = self._policy.failure_group
        mention_group = f"<!subteam^{group}> " if group else ""

        def line(say: Say) -> str:
            return mention_group + say("post.failed", rotation=name, channel=f"<#{channel_id}>")

        told = await self._poster.post(notice_channel, self._wording.text(notice_channel, line))
        if not told.is_success:
            logger.warning("oncall_handover_failure_notice_failed", rotation=handle, error_code=told.error_code)
