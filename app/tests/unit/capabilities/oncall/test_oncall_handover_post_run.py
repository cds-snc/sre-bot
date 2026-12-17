"""Unit tests for the handover post: who holds a rotation's shift is posted once in its channel at each handover.

The announcer runs over the real rotations source (a settable clock, stored swaps from a fake reader),
the real claims adapter on the in-memory conditional-write store, and the capability's real
catalogues through the host translator; a recording poster stands in for Slack and can refuse. The
post is asserted as the text Slack would receive (EN then FR lines), the claims by running twice and
by two announcers sharing one store as two replicas do, and the failure notice by where it goes.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from capabilities.oncall import plugin
from capabilities.oncall.adapters.claims import StorePostClaims
from capabilities.oncall.adapters.rotations import RotationsSource
from capabilities.oncall.domain import (
    ROTATIONS,
    Account,
    Coverage,
    Handover,
    HandoverPost,
    OnCallPerson,
    Override,
    Rotation,
    Schedule,
    SchedulePurpose,
    ScheduleReference,
)
from capabilities.oncall.service.announcements import HandoverAnnouncer, HandoverPolicy, PostWording
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from infrastructure.i18n import get_translation_service
from server.i18n.translator import CatalogueTranslator
from tests.factories.i18n import load_plugin_catalogues, reset_translation_service

pytestmark = pytest.mark.unit

TORONTO = ZoneInfo("America/Toronto")
HANDLE = "cl-atc-website"
CHANNEL = "C0WEBSITE1"
NOTICES = "C0SREOPS01"
ADMINS = "S0ADMINS01"


def _person(user_id: str) -> OnCallPerson:
    return OnCallPerson(email=None, account=Account("slack", None, user_id))


ALICE, BOB, CAROL = _person("UALICE"), _person("UBOB"), _person("UCAROL")
# Monday 2027-01-04 09:00 Toronto: Alice, then Bob, then Carol, one week each.
ROTATION = Rotation(
    name="CanadaLogin Website ATC",
    members=(ALICE, BOB, CAROL),
    weeks_per_shift=1,
    start=datetime(2027, 1, 4, 9, tzinfo=TORONTO),
    coverage=Coverage(weekdays=frozenset({1, 2, 3, 4, 5}), start=time(9), end=time(17)),
)
SCHEDULE = Schedule(
    ScheduleReference(ROTATIONS, HANDLE), ROTATION.name, (ROTATION,), (), purpose=SchedulePurpose.POINT_OF_CONTACT
)


@pytest.fixture(autouse=True)
def catalogues() -> Iterator[None]:
    load_plugin_catalogues(plugin.register_i18n_resources)
    yield
    reset_translation_service()


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@dataclass
class Overrides:
    """Stored swaps by shift date, or a read failure."""

    stored: Mapping[date, Override] = field(default_factory=dict)
    fails: bool = False

    async def overrides(self, handle: str) -> OperationResult[Mapping[date, Override]]:
        if self.fails:
            return OperationResult.transient_error("store down")
        return OperationResult.success(self.stored)


@dataclass
class Poster:
    """Records posts; ``answers`` by channel replaces success for that channel, once each."""

    answers: dict[str, list[OperationResult[None]]] = field(default_factory=dict)
    posts: list[tuple[str, str]] = field(default_factory=list)

    async def post(self, channel_id: str, text: str) -> OperationResult[None]:
        queued = self.answers.get(channel_id)
        if queued:
            return queued.pop(0)
        self.posts.append((channel_id, text))
        return OperationResult.success()

    async def direct_message(self, user_id: str, text: str) -> OperationResult[None]:
        raise AssertionError("the handover post sends no direct message")

    async def user_locale(self, user_id: str) -> OperationResult[str]:
        raise AssertionError("the handover post reads no locale")


def _store() -> InMemoryConditionalWriteStore:
    return InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)


def _announcer(
    clock: Clock,
    poster: Poster,
    *,
    store: InMemoryConditionalWriteStore | None = None,
    overrides: Overrides | None = None,
    post: HandoverPost = HandoverPost(CHANNEL),
    notice: tuple[str | None, str | None] = (NOTICES, ADMINS),
) -> HandoverAnnouncer:
    lookup = RotationsSource((SCHEDULE,), clock=clock, overrides=overrides or Overrides())
    return HandoverAnnouncer(
        {HANDLE: post},
        lookup=lookup,
        poster=poster,
        claims=StorePostClaims(store or _store()),
        wording=PostWording(CatalogueTranslator(get_translation_service()), lambda _: ("en-US", "fr-FR")),
        policy=HandoverPolicy(grace=timedelta(minutes=30), failure_channel=notice[0], failure_group=notice[1]),
        clock=clock,
    )


def _at(day: int, hour: int, minute: int = 0, month: int = 1) -> datetime:
    return datetime(2027, month, day, hour, minute, tzinfo=TORONTO)


async def test_the_handover_is_posted_once_in_english_then_french_naming_this_week_and_next() -> None:
    """Five minutes after Bob's handover: one post, two lines, Bob this week and Carol next; a second run posts nothing."""
    poster = Poster()
    announcer = _announcer(Clock(_at(11, 9, 5)), poster)

    await announcer.run()
    await announcer.run()

    ((channel, text),) = poster.posts
    english, french = text.split("\n")
    assert channel == CHANNEL
    assert english.startswith(":wave: CanadaLogin Website ATC: <@UBOB> is the point of contact from <!date^")
    assert "Next: <@UCAROL>, from <!date^" in english
    assert f"Hours: Mon–Fri 09:00–17:00 {_at(11, 9).tzname()}." in english
    assert french.startswith(":wave: CanadaLogin Website ATC : <@UBOB> est la personne-ressource du <!date^")
    assert "Ensuite : <@UCAROL>" in french
    assert "swapped" not in english


async def test_two_replicas_sharing_the_claims_post_the_handover_once() -> None:
    """Two announcers over one claims store, as two replicas, run the same tick: one post."""
    store, poster = _store(), Poster()
    clock = Clock(_at(11, 9, 1))

    await _announcer(clock, poster, store=store).run()
    await _announcer(clock, poster, store=store).run()

    assert len(poster.posts) == 1


@pytest.mark.parametrize("minutes", [30, 45, 24 * 60])
async def test_a_handover_older_than_the_grace_is_never_posted(minutes: int) -> None:
    """A run 30 minutes or more after the handover (a long outage, a deploy mid-week) posts nothing."""
    poster = Poster()

    await _announcer(Clock(_at(11, 9) + timedelta(minutes=minutes)), poster).run()

    assert poster.posts == []


async def test_the_post_follows_the_local_handover_across_daylight_saving() -> None:
    """On 2027-03-15, the first Monday after clocks spring forward, the post goes at 09:00 local, an hour earlier in UTC."""
    poster = Poster()

    await _announcer(Clock(_at(15, 9, 2, month=3)), poster).run()

    assert len(poster.posts) == 1
    early = Poster()
    await _announcer(Clock(_at(15, 8, 50, month=3)), early).run()
    assert early.posts == []


async def test_a_swapped_week_and_a_swapped_next_week_are_marked_without_a_reason() -> None:
    """Alice took Bob's week and Bob took Carol's: the post names Alice and Bob, each marked swapped."""
    stored = {
        date(2027, 1, 11): Override(date(2027, 1, 11), (Handover(None, ALICE),)),
        date(2027, 1, 18): Override(date(2027, 1, 18), (Handover(None, BOB),)),
    }
    poster = Poster()

    await _announcer(Clock(_at(11, 9, 5)), poster, overrides=Overrides(stored)).run()

    ((_, text),) = poster.posts
    english, french = text.split("\n")
    assert "<@UALICE> is the point of contact" in english and english.count("(swapped)") == 2
    assert "Next: <@UBOB>" in english
    assert french.count("(échange)") == 2


async def test_a_disabled_post_is_not_sent() -> None:
    """``enabled`` false in the rotation file stops the post."""
    poster = Poster()

    await _announcer(Clock(_at(11, 9, 5)), poster, post=HandoverPost(CHANNEL, enabled=False)).run()

    assert poster.posts == []


async def test_a_channel_the_bot_cannot_post_in_is_told_once_to_the_admins() -> None:
    """A private channel without the bot: the notice goes to the ops channel mentioning the admins, once, and is not retried."""
    refused = OperationResult.permanent_error("private", ErrorCode.CONVERSATION_NOT_WRITABLE)
    store, poster = _store(), Poster(answers={CHANNEL: [refused, refused]})
    clock = Clock(_at(11, 9, 5))

    await _announcer(clock, poster, store=store).run()
    clock.now += timedelta(minutes=5)
    await _announcer(clock, poster, store=store).run()

    ((channel, text),) = poster.posts
    english, french = text.split("\n")
    assert channel == NOTICES
    assert english.startswith(f"<!subteam^{ADMINS}> I could not post the CanadaLogin Website ATC handover in <#{CHANNEL}>")
    assert "Invite the bot to the channel" in english
    assert french.startswith(f"<!subteam^{ADMINS}> Je n'ai pas pu publier")


async def test_without_a_notice_channel_a_refused_post_is_only_logged() -> None:
    """With no failure notice channel configured, nothing else is posted."""
    refused = OperationResult.permanent_error("archived", ErrorCode.CONVERSATION_NOT_WRITABLE)
    poster = Poster(answers={CHANNEL: [refused]})

    await _announcer(Clock(_at(11, 9, 5)), poster, notice=(None, None)).run()

    assert poster.posts == []


async def test_a_rate_limited_post_is_retried_on_the_next_tick() -> None:
    """Slack refused before posting: the claim is released, and the next run within the grace posts."""
    limited = OperationResult(status=OperationStatus.TRANSIENT_ERROR, message="ratelimited", error_code=ErrorCode.RATE_LIMITED)
    store, poster = _store(), Poster(answers={CHANNEL: [limited]})
    clock = Clock(_at(11, 9, 5))

    await _announcer(clock, poster, store=store).run()
    assert poster.posts == []
    clock.now += timedelta(minutes=5)
    await _announcer(clock, poster, store=store).run()

    assert [channel for channel, _ in poster.posts] == [CHANNEL]


async def test_a_post_whose_outcome_is_unknown_is_not_repeated() -> None:
    """A timeout may have posted: the claim is completed, so a later run never posts a second copy."""
    unknown = OperationResult(status=OperationStatus.TRANSIENT_ERROR, message="Slack post did not answer")
    store, poster = _store(), Poster(answers={CHANNEL: [unknown]})
    clock = Clock(_at(11, 9, 5))

    await _announcer(clock, poster, store=store).run()
    clock.now += timedelta(minutes=5)
    await _announcer(clock, poster, store=store).run()

    assert poster.posts == []


async def test_a_stored_swap_read_failure_still_posts_the_scheduled_member() -> None:
    """The source answers the computed rotation when the store is down, as the usergroup sync does."""
    poster = Poster()

    await _announcer(Clock(_at(11, 9, 5)), poster, overrides=Overrides(fails=True)).run()

    ((_, text),) = poster.posts
    assert "<@UBOB> is the point of contact" in text
