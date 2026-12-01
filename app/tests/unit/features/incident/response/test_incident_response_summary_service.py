"""The catch-up summary service: the window and limit it reads, what the model receives, and its failures.

It runs over a transcript reader that records what it was asked and answers a classified
failure on request, and over the AI writing capability's in-memory writer, whose recorded
calls are what the model receives. The current time and the policy are passed in.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from capabilities.ai_writing.adapters.in_memory import InMemoryAIWriter, WritingCall
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from features.incident.core.api import CapturedMessage, ConversationReference, IncidentTranscriptReader, TranscriptMessage
from features.incident.response.service.summary import SummaryPolicy, summarize_incident_conversation
from tests.factories.incident import slack_conversation

pytestmark = pytest.mark.unit

# 12:00 UTC is 07:00 EST in Toronto.
AT = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
STARTED = datetime(2026, 2, 28, 9, 30, tzinfo=UTC)
MESSAGES = (
    TranscriptMessage(author="Ada", text="prod is down", posted_at=STARTED),
    TranscriptMessage(author="Bob", text="on it, rolling back"),
)
CONVERSATION = slack_conversation("C123")
POLICY = SummaryPolicy(
    history_limit=200,
    max_history_limit=500,
    default_since=timedelta(hours=24),
    time_zone="America/Toronto",
    max_output_tokens=3000,
)


class FakeTranscriptReader:
    """An ``IncidentTranscriptReader`` that records how it was asked; ``read_fails`` and ``start_fails`` are transient failures."""

    def __init__(
        self,
        messages: Sequence[TranscriptMessage] = MESSAGES,
        started_at: datetime | None = STARTED,
        *,
        read_fails: bool = False,
        start_fails: bool = False,
    ) -> None:
        self._messages = messages
        self._started_at = started_at
        self._read_fails = read_fails
        self._start_fails = start_fails
        self.start_lookups: list[ConversationReference] = []
        self.reads: list[dict[str, Any]] = []

    async def conversation_started_at(self, conversation: ConversationReference) -> OperationResult[datetime | None]:
        self.start_lookups.append(conversation)
        if self._start_fails:
            return OperationResult.transient_error("Slack transcript read failed: ratelimited", "ratelimited")
        return OperationResult.success(self._started_at)

    async def read_transcript(
        self,
        conversation: ConversationReference,
        *,
        since: datetime,
        limit: int,
        exclude_own_and_system_messages: bool = False,
    ) -> OperationResult[Sequence[TranscriptMessage]]:
        self.reads.append(
            {
                "conversation": conversation,
                "since": since,
                "limit": limit,
                "exclude_own_and_system_messages": exclude_own_and_system_messages,
            }
        )
        if self._read_fails:
            return OperationResult.transient_error("Slack transcript read failed: ratelimited", "ratelimited")
        return OperationResult.success(self._messages)

    async def read_message(self, conversation: ConversationReference, message_id: str) -> OperationResult[CapturedMessage]:
        raise NotImplementedError

    async def read_permalink(self, conversation: ConversationReference, message_id: str) -> OperationResult[str]:
        raise NotImplementedError

    async def people_posted_since(self, conversation: ConversationReference, since: datetime) -> OperationResult[bool]:
        raise NotImplementedError


async def _summarize(
    reader: FakeTranscriptReader | None = None,
    writer: InMemoryAIWriter | None = None,
    *,
    policy: SummaryPolicy = POLICY,
    at: datetime = AT,
    since: timedelta | None = None,
    limit: int | None = None,
) -> OperationResult[str]:
    return await summarize_incident_conversation(
        reader or FakeTranscriptReader(),
        writer or InMemoryAIWriter(),
        policy,
        CONVERSATION,
        at=at,
        since=since,
        limit=limit,
    )


async def _written(*messages: TranscriptMessage, policy: SummaryPolicy = POLICY, at: datetime = AT) -> WritingCall:
    """Summarize ``messages`` and return the one call the model received."""
    writer = InMemoryAIWriter()
    await _summarize(FakeTranscriptReader(messages or MESSAGES), writer, policy=policy, at=at)
    (call,) = writer.calls
    return call


def test_fake_reader_satisfies_the_interface() -> None:
    assert isinstance(FakeTranscriptReader(), IncidentTranscriptReader)


class TestWindow:
    async def test_since_reads_from_now_minus_since_without_asking_for_the_start(self) -> None:
        reader = FakeTranscriptReader()

        await _summarize(reader, since=timedelta(hours=2))

        assert reader.reads[0]["since"] == AT - timedelta(hours=2)
        assert reader.start_lookups == []

    async def test_without_since_the_window_starts_when_the_conversation_started(self) -> None:
        reader = FakeTranscriptReader()

        await _summarize(reader)

        assert reader.start_lookups == [CONVERSATION]
        assert reader.reads[0]["since"] == STARTED

    @pytest.mark.parametrize("reader", [FakeTranscriptReader(started_at=None), FakeTranscriptReader(start_fails=True)])
    async def test_an_unknown_or_unread_start_falls_back_to_the_default_window(self, reader: FakeTranscriptReader) -> None:
        await _summarize(reader)

        assert reader.reads[0]["since"] == AT - timedelta(hours=24)


@pytest.mark.parametrize(("limit", "expected"), [(None, 200), (0, 200), (-5, 200), (50, 50), (500, 500), (9999, 500)])
async def test_limit_defaults_when_missing_or_not_positive_and_is_capped(limit: int | None, expected: int) -> None:
    reader = FakeTranscriptReader()

    await _summarize(reader, limit=limit)

    assert reader.reads[0]["limit"] == expected


@pytest.mark.parametrize("limit", [None, 0, 150])
async def test_a_default_above_the_maximum_is_capped_too(limit: int | None) -> None:
    """The two bounds are set separately, so the maximum holds whichever of them the limit comes from."""
    reader = FakeTranscriptReader()

    await _summarize(reader, policy=replace(POLICY, history_limit=200, max_history_limit=100), limit=limit)

    assert reader.reads[0]["limit"] == 100


async def test_transcript_is_read_once_without_own_posts_or_system_events() -> None:
    reader = FakeTranscriptReader()

    await _summarize(reader)

    (read,) = reader.reads
    assert read["conversation"] == CONVERSATION
    assert read["exclude_own_and_system_messages"] is True


class TestWhatTheModelReceives:
    async def test_the_current_time_then_the_lines_in_order_each_in_the_policy_zone(self) -> None:
        """Without times a multi-day transcript reads as one moment; an untimed message has no prefix."""
        call = await _written()

        assert call.source == (
            "Current time: 2026-03-01 07:00 EST\n"
            "\n"
            "Incident channel transcript:\n"
            "[2026-02-28 04:30 EST] Ada: prod is down\n"
            "Bob: on it, rolling back"
        )

    async def test_each_time_is_rendered_with_its_own_daylight_saving_offset(self) -> None:
        """A summer line and the previous day's local date are both right, whatever season it is now."""
        call = await _written(
            TranscriptMessage(author="Ada", text="prod is down", posted_at=datetime(2026, 9, 17, 3, 56, tzinfo=UTC)),
            at=datetime(2026, 9, 25, 16, 0, tzinfo=UTC),
        )

        assert call.source.startswith("Current time: 2026-09-25 12:00 EDT\n")
        assert call.source.endswith("[2026-09-16 23:56 EDT] Ada: prod is down")

    async def test_a_later_reversal_stays_after_the_earlier_state_each_dated(self) -> None:
        """The order and the dates let the model tell a lifted measure from the current state."""
        call = await _written(
            TranscriptMessage(
                "Nathaniel", "All out-of-country requests are blocked now.", datetime(2026, 9, 17, 14, 52, tzinfo=UTC)
            ),
            TranscriptMessage(
                "Nathaniel", "Either that or we block PK at the WAF again.", datetime(2026, 9, 24, 13, 13, tzinfo=UTC)
            ),
        )

        assert call.source.splitlines()[-2:] == [
            "[2026-09-17 10:52 EDT] Nathaniel: All out-of-country requests are blocked now.",
            "[2026-09-24 09:13 EDT] Nathaniel: Either that or we block PK at the WAF again.",
        ]

    async def test_the_policy_budget_is_passed_and_no_temperature(self) -> None:
        call = await _written(policy=replace(POLICY, max_output_tokens=1200))

        assert (call.max_output_tokens, call.temperature) == (1200, None)

    async def test_the_prompt_judges_current_status_by_recency(self) -> None:
        instructions = (await _written()).instructions

        for rule in (
            "incident-response assistant",
            "Later messages supersede earlier ones",
            "current time",
            "last confirmed",
            "past tense",
            "no later message answers",
        ):
            assert rule in instructions

    async def test_the_mrkdwn_rules_follow_the_content_prompt_once(self) -> None:
        instructions = (await _written()).instructions

        assert instructions.count("Format the summary using Slack mrkdwn") == 1
        assert instructions.index("incident-response assistant") < instructions.index("Format the summary using Slack mrkdwn")


async def test_the_written_text_is_the_summary() -> None:
    result = await _summarize(writer=InMemoryAIWriter(respond=lambda source, instructions: "A tidy summary"))

    assert result.data == "A tidy summary"


async def test_without_ai_writing_nothing_is_read_and_no_model_is_called() -> None:
    reader, writer = FakeTranscriptReader(), InMemoryAIWriter(available=False)

    result = await _summarize(reader, writer)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.AI_WRITING_UNAVAILABLE)
    assert (reader.start_lookups, reader.reads, writer.calls) == ([], [], [])


@pytest.mark.parametrize("reader", [FakeTranscriptReader(messages=()), FakeTranscriptReader(read_fails=True)])
async def test_nothing_read_or_a_failed_read_is_an_empty_history_and_calls_no_model(reader: FakeTranscriptReader) -> None:
    writer = InMemoryAIWriter()

    result = await _summarize(reader, writer)

    assert (result.status, result.error_code) == (OperationStatus.PERMANENT_ERROR, ErrorCode.EMPTY_HISTORY)
    assert writer.calls == []


async def test_the_writers_error_is_returned_unchanged() -> None:
    error: OperationResult[str] = OperationResult.transient_error("rate limited", "RATE_LIMITED", retry_after=7)

    assert await _summarize(writer=InMemoryAIWriter(result=error)) is error
