"""The catch-up summary service: the command check, the security guard, the window, what the model receives, and its failures.

It runs over a transcript reader that records what it was asked and answers a classified
failure on request, and over the AI writing capability's in-memory writer, whose recorded
calls are what the model receives, over the in-memory incident store holding one incident
on the conversation (``_Incidents`` counts and can fail its reads). The current time and
the policy are passed in. Log events are read with structlog's ``capture_logs``.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from structlog.testing import capture_logs

from capabilities.ai_writing.adapters.in_memory import InMemoryAIWriter, WritingCall
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from features.incident.common.settings import SecurityIncidentAI
from features.incident.core.adapters.in_memory import InMemoryIncidentStore
from features.incident.core.api import (
    CapturedMessage,
    ConversationReference,
    Incident,
    IncidentTranscriptReader,
    TranscriptMessage,
)
from features.incident.response.service.summary import SummaryPolicy, summarize_incident_conversation
from tests.factories.incident import binding_on, declared_incident, incident_on, slack_conversation

pytestmark = pytest.mark.unit

# 12:00 UTC is 07:00 EST in Toronto.
AT = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
STARTED = datetime(2026, 2, 28, 9, 30, tzinfo=UTC)
MESSAGES = (
    TranscriptMessage(author="Ada", text="prod is down", posted_at=STARTED),
    TranscriptMessage(author="Bob", text="on it, rolling back"),
)
INCIDENT_ID = "inc-uuid-1"
CONVERSATION = slack_conversation("C123")
POLICY = SummaryPolicy(
    history_limit=200,
    max_history_limit=500,
    default_since=timedelta(hours=24),
    time_zone="America/Toronto",
    max_output_tokens=3000,
    security_incident_ai=SecurityIncidentAI.CONFIRM,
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


class _Incidents(InMemoryIncidentStore):
    """Holds the one incident; counts its lookups and flag reads, and answers ``lookup`` or ``flag`` when given."""

    def __init__(
        self,
        *incidents: Incident,
        lookup: OperationResult[Incident] | None = None,
        flag: OperationResult[bool] | None = None,
    ) -> None:
        super().__init__()
        for incident in incidents or (incident_on("C123", INCIDENT_ID),):
            self.seed(incident)
        self._lookup = lookup
        self._flag = flag
        self.lookups: list[ConversationReference] = []
        self.flag_reads: list[str] = []

    async def find_by_conversation(self, conversation: ConversationReference) -> OperationResult[Incident]:
        self.lookups.append(conversation)
        return self._lookup if self._lookup is not None else await super().find_by_conversation(conversation)

    async def read_security_flag(self, incident_id: str) -> OperationResult[bool]:
        self.flag_reads.append(incident_id)
        return self._flag if self._flag is not None else await super().read_security_flag(incident_id)


def _security_incidents() -> _Incidents:
    return _Incidents(incident_on("C123", INCIDENT_ID, security_incident=True))


async def _summarize(
    reader: FakeTranscriptReader | None = None,
    writer: InMemoryAIWriter | None = None,
    *,
    incidents: _Incidents | None = None,
    security_confirmed: bool = False,
    policy: SummaryPolicy = POLICY,
    at: datetime = AT,
    since: timedelta | None = None,
    limit: int | None = None,
) -> OperationResult[str]:
    return await summarize_incident_conversation(
        incidents or _Incidents(),
        reader or FakeTranscriptReader(),
        writer or InMemoryAIWriter(),
        policy,
        CONVERSATION,
        user_id="U9",
        security_confirmed=security_confirmed,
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


class TestCommandCheck:
    @pytest.mark.parametrize(
        "lookup",
        [
            OperationResult[Incident].error(OperationStatus.NOT_FOUND, "none", error_code=ErrorCode.NOT_AN_INCIDENT),
            OperationResult[Incident].permanent_error("two", error_code=ErrorCode.AMBIGUOUS_INCIDENT_CONVERSATION),
            OperationResult[Incident].permanent_error("bad", error_code=ErrorCode.INCIDENT_RECORD_UNREADABLE),
        ],
        ids=["not-an-incident", "ambiguous", "unreadable"],
    )
    async def test_a_refused_lookup_is_returned_classified_and_nothing_is_read_or_written(
        self, lookup: OperationResult[Incident]
    ) -> None:
        reader, writer, incidents = FakeTranscriptReader(), InMemoryAIWriter(), _Incidents(lookup=lookup)

        result = await _summarize(reader, writer, incidents=incidents)

        assert (result.status, result.error_code, result.data) == (lookup.status, lookup.error_code, None)
        assert (reader.start_lookups, reader.reads, writer.calls, incidents.flag_reads) == ([], [], [], [])

    async def test_a_failed_lookup_has_its_own_code_and_logs_the_stores(self) -> None:
        """The store's code could also be the writer's, so the failed read is named and the store's code only logged."""
        lookup = OperationResult[Incident].transient_error("throttled", error_code="THROTTLED", retry_after=3)
        reader, writer, incidents = FakeTranscriptReader(), InMemoryAIWriter(), _Incidents(lookup=lookup)

        with capture_logs() as logs:
            result = await _summarize(reader, writer, incidents=incidents)

        assert (result.status, result.error_code) == (OperationStatus.TRANSIENT_ERROR, ErrorCode.INCIDENT_LOOKUP_FAILED)
        assert (result.retry_after, result.data) == (3, None)
        assert (reader.start_lookups, reader.reads, writer.calls, incidents.flag_reads) == ([], [], [], [])
        (event,) = logs
        assert (event["event"], event["log_level"]) == ("incident_summary_lookup_failed", "warning")
        assert (event["status"], event["read_error_code"]) == (OperationStatus.TRANSIENT_ERROR, "THROTTLED")

    async def test_the_records_conversation_is_read_not_the_one_the_command_ran_in(self) -> None:
        """Run from a secondary conversation, the summary is still of the incident's own."""
        reader, incidents = FakeTranscriptReader(), _Incidents(incident_on("C0PRIMARY", INCIDENT_ID))
        incidents.bind(binding_on("C123", INCIDENT_ID, primary=False))

        await _summarize(reader, incidents=incidents)

        assert reader.start_lookups == [slack_conversation("C0PRIMARY")]
        assert [read["conversation"] for read in reader.reads] == [slack_conversation("C0PRIMARY")]

    async def test_an_incident_without_a_conversation_is_an_empty_history_and_reads_nothing(self) -> None:
        reader, writer = FakeTranscriptReader(), InMemoryAIWriter()
        incidents = _Incidents(lookup=OperationResult.success(declared_incident(INCIDENT_ID)))
        incidents.seed(declared_incident(INCIDENT_ID))

        result = await _summarize(reader, writer, incidents=incidents)

        assert result.error_code == ErrorCode.EMPTY_HISTORY
        assert (reader.start_lookups, reader.reads, writer.calls) == ([], [], [])

    async def test_without_ai_writing_no_incident_is_looked_up(self) -> None:
        incidents = _security_incidents()

        result = await _summarize(writer=InMemoryAIWriter(available=False), incidents=incidents)

        assert result.error_code == ErrorCode.AI_WRITING_UNAVAILABLE
        assert (incidents.lookups, incidents.flag_reads) == ([], [])


class TestSecurityConfirmation:
    UNREADABLE = OperationResult[bool].transient_error("throttled", error_code="THROTTLED")

    @pytest.mark.parametrize(
        ("incidents", "code"),
        [
            (_security_incidents(), ErrorCode.SECURITY_CONFIRMATION_REQUIRED),
            (_Incidents(flag=UNREADABLE), ErrorCode.SECURITY_FLAG_UNREADABLE),
            (_Incidents(flag=OperationResult[bool].success(None)), ErrorCode.SECURITY_CONFIRMATION_REQUIRED),
        ],
        ids=["security-incident", "unreadable-flag", "absent-flag"],
    )
    async def test_it_is_refused_and_nothing_is_read_or_written_until_confirmed(
        self, incidents: _Incidents, code: ErrorCode
    ) -> None:
        reader, writer = FakeTranscriptReader(), InMemoryAIWriter()

        result = await _summarize(reader, writer, incidents=incidents)

        assert (result.status, result.error_code, result.data) == (OperationStatus.PERMANENT_ERROR, code, None)
        assert (reader.start_lookups, reader.reads, writer.calls) == ([], [], [])

    async def test_confirmed_it_reads_no_flag_and_writes_once(self) -> None:
        writer, incidents = InMemoryAIWriter(), _security_incidents()

        result = await _summarize(writer=writer, incidents=incidents, security_confirmed=True)

        assert result.is_success
        assert (len(writer.calls), incidents.flag_reads) == (1, [])

    async def test_an_incident_that_is_not_a_security_incident_needs_no_confirmation(self) -> None:
        incidents = _Incidents()

        assert (await _summarize(incidents=incidents)).is_success
        assert incidents.flag_reads == [INCIDENT_ID]

    async def test_a_confirmed_summary_is_logged_once_with_the_incident_the_user_and_the_action(self) -> None:
        with capture_logs() as logs:
            await _summarize(incidents=_security_incidents(), security_confirmed=True)

        assert [log for log in logs if log["event"] == "incident_security_confirmed"] == [
            {
                "event": "incident_security_confirmed",
                "log_level": "info",
                "incident_id": INCIDENT_ID,
                "user_id": "U9",
                "action": "summarize",
            }
        ]

    async def test_a_refusal_is_logged_with_the_incident(self) -> None:
        with capture_logs() as logs:
            await _summarize(incidents=_security_incidents())

        (event,) = [log for log in logs if log["event"].startswith("incident_s") and "security" in log["event"]]
        assert (event["event"], event["log_level"]) == ("incident_summary_security_confirmation_required", "info")
        assert (event["incident_id"], event["error_code"]) == (INCIDENT_ID, ErrorCode.SECURITY_CONFIRMATION_REQUIRED)

    async def test_an_unreadable_flag_is_logged_as_a_warning_with_the_read_error(self) -> None:
        with capture_logs() as logs:
            result = await _summarize(incidents=_Incidents(flag=self.UNREADABLE))

        (event,) = [log for log in logs if log["event"].startswith("incident_s") and "security" in log["event"]]
        assert (event["event"], event["log_level"]) == ("incident_summary_security_flag_unreadable", "warning")
        assert result.error_code == ErrorCode.SECURITY_FLAG_UNREADABLE
        assert (event["status"], event["read_error_code"]) == (OperationStatus.TRANSIENT_ERROR, "THROTTLED")
        assert (event["incident_id"], event["error_code"]) == (INCIDENT_ID, ErrorCode.SECURITY_FLAG_UNREADABLE)

    @pytest.mark.parametrize("confirmed", [True, False])
    async def test_no_log_holds_message_text(self, confirmed: bool) -> None:
        """The transcript holds a distinctive message; every captured value is checked for it."""
        with capture_logs() as logs:
            await _summarize(
                FakeTranscriptReader((TranscriptMessage("Ada", "credentials leaked", STARTED),)),
                incidents=_security_incidents(),
                security_confirmed=confirmed,
            )

        assert logs
        assert all("credentials leaked" not in str(value) for log in logs for value in log.values())


@pytest.mark.parametrize("confirmed", [True, False])
class TestSwitchedOff:
    """The off rule: no confirmation answers the refusal, so a press from before the switch is refused too."""

    OFF = replace(POLICY, security_incident_ai=SecurityIncidentAI.OFF)
    UNREADABLE = OperationResult[bool].transient_error("throttled", error_code="THROTTLED")

    @pytest.mark.parametrize(
        ("flag", "event", "level"),
        [
            (None, "incident_summary_security_ai_off", "info"),
            (UNREADABLE, "incident_summary_security_flag_unreadable", "warning"),
        ],
        ids=["security-incident", "unreadable-flag"],
    )
    async def test_it_is_refused_and_nothing_is_read_or_written(
        self, flag: OperationResult[bool] | None, event: str, level: str, confirmed: bool
    ) -> None:
        reader, writer = FakeTranscriptReader(), InMemoryAIWriter()
        incidents = _security_incidents() if flag is None else _Incidents(flag=flag)

        with capture_logs() as logs:
            result = await _summarize(reader, writer, incidents=incidents, policy=self.OFF, security_confirmed=confirmed)

        assert (result.status, result.error_code, result.data) == (
            OperationStatus.PERMANENT_ERROR,
            ErrorCode.SECURITY_INCIDENT_AI_OFF,
            None,
        )
        assert (reader.start_lookups, reader.reads, writer.calls) == ([], [], [])
        (logged,) = logs
        assert (logged["event"], logged["log_level"]) == (event, level)
        assert (logged["incident_id"], logged["error_code"]) == (INCIDENT_ID, ErrorCode.SECURITY_INCIDENT_AI_OFF)

    async def test_an_incident_that_is_not_a_security_incident_is_summarized(self, confirmed: bool) -> None:
        writer = InMemoryAIWriter()

        assert (await _summarize(writer=writer, policy=self.OFF, security_confirmed=confirmed)).is_success
        assert len(writer.calls) == 1
