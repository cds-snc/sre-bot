"""The stale-channel nudge run: which open incidents get a notice, and that each gets at most one per UTC day.

The service runs over the core in-memory incident store and conversation, an activity
reader answering per channel, and claims over the in-memory conditional-write store.
Failures come from overriding one method. Assertions read the channels' posts, the
events sent and the outcome counts.
"""

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, cast

import pytest

from contracts.languages import MultilingualText
from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from features.incident.core.adapters.in_memory import InMemoryIncidentConversation, InMemoryIncidentStore
from features.incident.core.api import (
    ConversationReference,
    Incident,
    IncidentConversation,
    IncidentStore,
    IncidentTranscriptReader,
)
from features.incident.response import providers
from features.incident.response.service.nudge import (
    NudgeNotice,
    NudgeOutcome,
    NudgePorts,
    OpenIncidentsUnreadableError,
    nudge_stale_incidents,
)
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from tests.factories.incident import (
    DECLARED_AT,
    SLACK_TENANT,
    declared_incident,
    incident_on,
    incident_store_with,
    slack_conversation,
)

pytestmark = pytest.mark.unit

STALE_AFTER = timedelta(days=14)
AT = DECLARED_AT + timedelta(days=20)
DOWN: OperationResult[Any] = OperationResult.transient_error("down", error_code="ServiceUnavailable")
REFUSED: OperationResult[Any] = OperationResult.permanent_error("refused", ErrorCode.CONVERSATION_NOT_WRITABLE)


class _Reader:
    """Says which channels a person posted in, and records each window it was asked about."""

    def __init__(self) -> None:
        self.busy: set[str] = set()
        self.fails: Mapping[str, OperationResult[bool]] = {}
        self.since: list[datetime] = []

    async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
        self.since.append(since)
        await asyncio.sleep(0)
        failure = self.fails.get(conversation.vendor_id)
        return failure or OperationResult.success(conversation.vendor_id in self.busy)


class _Conversation(InMemoryIncidentConversation):
    """Posts answer ``post_fails`` or raise ``post_raises`` for the channels they name."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(tenant=SLACK_TENANT, **kwargs)
        self.post_fails: dict[str, OperationResult[Any]] = {}
        self.post_raises: dict[str, Exception] = {}

    async def post(self, conversation: ConversationReference, text: Any, **kwargs: Any) -> OperationResult[Any]:
        if conversation.vendor_id in self.post_raises:
            raise self.post_raises[conversation.vendor_id]
        failure = self.post_fails.get(conversation.vendor_id)
        return failure or await super().post(conversation, text, **kwargs)


class _Events:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def send(self, event: str, message: Mapping[str, str]) -> None:
        assert event == "sent_stale_channel_notification"
        self.sent.append((message["incident_id"], message["conversation_id"]))


class _DownStore(InMemoryIncidentStore):
    async def list_open(self) -> OperationResult[Any]:
        return DOWN


class _Run:
    def __init__(self, *incidents: Incident, store: IncidentStore | None = None, **channels: Any) -> None:
        self.incidents = store or incident_store_with(*incidents)
        self.conversations = _Conversation(**(channels or {"open_ids": ["C0ONE", "C0TWO"]}))
        self.reader = _Reader()
        self.events = _Events()
        self.claims = InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)
        self.unrenderable: set[str] = set()

    async def run(self, at: datetime = AT) -> Mapping[NudgeOutcome, int]:
        ports = NudgePorts(
            incidents=self.incidents,
            conversations=cast(IncidentConversation, self.conversations),
            transcripts=cast(IncidentTranscriptReader, self.reader),
            claims=providers.claims(self.claims),
            events=self.events,
        )
        return await nudge_stale_incidents(ports, self._render, at=at, stale_after=STALE_AFTER)

    def _render(self, conversation: ConversationReference) -> NudgeNotice:
        if conversation.vendor_id in self.unrenderable:
            raise KeyError("stale.notice")
        return _notice(conversation)

    def posts(self, channel_id: str) -> int:
        return len(self.conversations.posts_in(slack_conversation(channel_id)))


def _notice(conversation: ConversationReference) -> NudgeNotice:
    text = MultilingualText((("en-US", f"quiet {conversation.vendor_id}"),))
    return NudgeNotice(text=text, blocks=({"type": "actions"},))


async def test_a_quiet_old_incident_gets_one_notice_with_its_blocks_and_one_event() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"))

    counts = await run.run()

    assert run.conversations.posts_in(slack_conversation("C0ONE")) == ("quiet C0ONE",)
    assert run.conversations.blocks_in(slack_conversation("C0ONE")) == (({"type": "actions"},),)
    assert run.events.sent == [("inc-1", "C0ONE")]
    assert run.reader.since == [AT - STALE_AFTER]
    assert counts == {NudgeOutcome.POSTED: 1}


async def test_an_incident_declared_within_the_window_is_not_read_or_nudged() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"))

    counts = await run.run(DECLARED_AT + STALE_AFTER - timedelta(minutes=1))

    assert (run.posts("C0ONE"), run.reader.since, counts) == (0, [], {NudgeOutcome.RECENT: 1})


async def test_a_conversation_where_a_person_posted_is_not_nudged() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"), incident_on("C0TWO", "inc-2"))
    run.reader.busy = {"C0ONE"}

    counts = await run.run()

    assert (run.posts("C0ONE"), run.posts("C0TWO")) == (0, 1)
    assert counts == {NudgeOutcome.ACTIVE: 1, NudgeOutcome.POSTED: 1}


async def test_a_second_run_the_same_day_posts_nothing_and_the_next_day_posts_again() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"))

    await run.run()
    again = await run.run(AT + timedelta(minutes=10))
    assert (run.posts("C0ONE"), again) == (1, {NudgeOutcome.ALREADY_NOTIFIED: 1})
    assert run.events.sent == [("inc-1", "C0ONE")]

    await run.run(AT + timedelta(days=1))
    assert run.posts("C0ONE") == 2


async def test_two_concurrent_runs_post_one_notice() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"))

    await asyncio.gather(run.run(), run.run())

    assert run.posts("C0ONE") == 1


@pytest.mark.parametrize("channels", [{"archived_ids": ["C0ONE"]}, {"private_non_member_ids": ["C0ONE"]}])
async def test_a_conversation_the_bot_cannot_join_is_skipped_without_being_read(channels: dict[str, list[str]]) -> None:
    run = _Run(incident_on("C0ONE", "inc-1"), **channels)

    counts = await run.run()

    assert (run.posts("C0ONE"), run.reader.since, counts) == (0, [], {NudgeOutcome.SKIPPED: 1})


async def test_the_bot_joins_before_it_reads_and_posts() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"), non_member_ids=["C0ONE"])

    await run.run()

    assert run.conversations.joined == [slack_conversation("C0ONE")]
    assert run.posts("C0ONE") == 1


async def test_an_incident_without_a_conversation_is_skipped() -> None:
    run = _Run(declared_incident("inc-api"))

    assert await run.run() == {NudgeOutcome.SKIPPED: 1}


async def test_an_unread_activity_is_never_taken_for_silence() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"), incident_on("C0TWO", "inc-2"))
    run.reader.fails = {"C0ONE": DOWN}

    counts = await run.run()

    assert (run.posts("C0ONE"), run.posts("C0TWO")) == (0, 1)
    assert counts == {NudgeOutcome.FAILED: 1, NudgeOutcome.POSTED: 1}


async def test_a_refused_post_frees_its_claim_and_does_not_stop_the_run() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"), incident_on("C0TWO", "inc-2"))
    run.conversations.post_fails = {"C0ONE": REFUSED}

    counts = await run.run()
    assert counts == {NudgeOutcome.FAILED: 1, NudgeOutcome.POSTED: 1}
    assert run.events.sent == [("inc-2", "C0TWO")]

    run.conversations.post_fails = {}
    await run.run()
    assert (run.posts("C0ONE"), run.posts("C0TWO")) == (1, 1)


async def test_a_notice_that_cannot_be_rendered_leaves_no_claim_so_a_later_run_posts() -> None:
    run = _Run(incident_on("C0ONE", "inc-1"), incident_on("C0TWO", "inc-2"))
    run.unrenderable = {"C0ONE"}

    assert await run.run() == {NudgeOutcome.FAILED: 1, NudgeOutcome.POSTED: 1}

    run.unrenderable = set()
    assert await run.run() == {NudgeOutcome.POSTED: 1, NudgeOutcome.ALREADY_NOTIFIED: 1}
    assert (run.posts("C0ONE"), run.posts("C0TWO")) == (1, 1)


@pytest.mark.parametrize("unconfirmed", ["raises", "transient"])
async def test_a_post_that_may_have_landed_is_not_posted_again_that_day(unconfirmed: str) -> None:
    run = _Run(incident_on("C0ONE", "inc-1"), incident_on("C0TWO", "inc-2"))
    if unconfirmed == "raises":
        run.conversations.post_raises = {"C0ONE": TimeoutError()}
    else:
        run.conversations.post_fails = {"C0ONE": DOWN}

    assert await run.run() == {NudgeOutcome.FAILED: 1, NudgeOutcome.POSTED: 1}

    run.conversations.post_raises, run.conversations.post_fails = {}, {}
    assert await run.run() == {NudgeOutcome.ALREADY_NOTIFIED: 2}
    assert run.posts("C0ONE") == 0


async def test_a_failed_listing_raises_to_the_scheduler_boundary() -> None:
    run = _Run(store=_DownStore())

    with pytest.raises(OpenIncidentsUnreadableError, match="ServiceUnavailable"):
        await run.run()
