"""Capture and removal of one message: the record first, then the report, once per delivery.

The services run over the core in-memory incident store, timeline store and report, a
transcript reader answering a canned message, and claims over the in-memory
conditional-write store. Stores are made to fail by overriding one method. Assertions
read the outcome, the timeline records and the report's timeline.
"""

from dataclasses import replace
from datetime import datetime
from typing import Any, cast

import pytest

from contracts.operations.codes import ErrorCode
from contracts.operations.result import OperationResult
from contracts.operations.status import OperationStatus
from contracts.workplace import WorkplaceSystem
from features.incident.core.adapters.in_memory import InMemoryIncidentReport, InMemoryIncidentStore, InMemoryTimelineStore
from features.incident.core.api import (
    CapturedMessage,
    ConversationReference,
    Incident,
    IncidentTranscriptReader,
    MessageReference,
    ReportReference,
    TimelineEntry,
    slack_message_posted_at,
)
from features.incident.response import providers
from features.incident.response.service.capture import (
    CaptureOutcome,
    CapturePorts,
    CaptureResult,
    capture_message,
    remove_message,
)
from infrastructure.coordination.in_memory import InMemoryConditionalWriteStore
from tests.factories.incident import GOOGLE_TENANT, incident_on, incident_store_with, slack_conversation

pytestmark = pytest.mark.unit

CONVERSATION = slack_conversation("C0INCIDENT")
INCIDENT_ID = "inc-1"
TS = "1760000300.000100"
LINK = "https://cds.slack.com/archives/C0INCIDENT/p1760000300000100"
REPORT = ReportReference(system=WorkplaceSystem.GOOGLE, tenant=GOOGLE_TENANT, vendor_id="D0REPORT")
POSTED_AT = cast(datetime, slack_message_posted_at(TS))
INCIDENT = replace(incident_on("C0INCIDENT", INCIDENT_ID), report=REPORT)
DOWN: OperationResult[Any] = OperationResult.transient_error("down", error_code="ServiceUnavailable")
TIMED_OUT: OperationResult[Any] = OperationResult.transient_error("timed out", error_code=ErrorCode.TIMEOUT)


class _Reader:
    """Answers one message and its link; each read can be replaced by a failure or raise."""

    def __init__(self, text: str = "Rolled back the deploy") -> None:
        reference = MessageReference(
            system=WorkplaceSystem.SLACK,
            tenant=CONVERSATION.tenant,
            conversation_id=CONVERSATION.vendor_id,
            message_id=TS,
            url=LINK,
        )
        self.message: OperationResult[CapturedMessage] = OperationResult.success(
            CapturedMessage(author="Jane Doe", text=text, posted_at=POSTED_AT, reference=reference)
        )
        self.link: OperationResult[str] = OperationResult.success(LINK)
        self.raises: Exception | None = None

    async def read_message(self, conversation: ConversationReference, message_id: str) -> OperationResult[CapturedMessage]:
        if self.raises is not None:
            raise self.raises
        return self.message

    async def read_permalink(self, conversation: ConversationReference, message_id: str) -> OperationResult[str]:
        if self.raises is not None:
            raise self.raises
        return self.link


class _Timeline(InMemoryTimelineStore):
    def __init__(self) -> None:
        super().__init__()
        self.fails: OperationResult[Any] | None = None

    async def append(self, entry: TimelineEntry) -> OperationResult[TimelineEntry]:
        return self.fails or await super().append(entry)

    async def remove(self, incident_id: str, *, posted_at: datetime, entry_id: str) -> OperationResult[None]:
        return self.fails or await super().remove(incident_id, posted_at=posted_at, entry_id=entry_id)


class _Report(InMemoryIncidentReport):
    def __init__(self) -> None:
        super().__init__(tenant=GOOGLE_TENANT, folder_id="F0", report_template_id="T0")
        self.seed_sections(REPORT, [])
        self.fails: OperationResult[Any] | None = None
        self.writes = 0

    async def append_timeline_entry(self, report: ReportReference, entry: TimelineEntry) -> OperationResult[None]:
        self.writes += 1
        return self.fails or await super().append_timeline_entry(report, entry)

    async def remove_timeline_entry(self, report: ReportReference, message: MessageReference) -> OperationResult[None]:
        self.writes += 1
        return self.fails or await super().remove_timeline_entry(report, message)


class _Incidents(InMemoryIncidentStore):
    """Answers every lookup with one failure."""

    def __init__(self, failure: OperationResult[Incident]) -> None:
        super().__init__()
        self._failure = failure

    async def find_by_conversation(self, conversation: ConversationReference) -> OperationResult[Incident]:
        return self._failure


class _Surface:
    def __init__(self, incidents: InMemoryIncidentStore | None = None, text: str = "Rolled back the deploy") -> None:
        self.reader = _Reader(text)
        self.timeline = _Timeline()
        self.report = _Report()
        self.claims_store = InMemoryConditionalWriteStore(record_ttl_seconds=3600, in_progress_ttl_seconds=300)
        self.ports = CapturePorts(
            incidents=incidents if incidents is not None else incident_store_with(INCIDENT),
            timeline=self.timeline,
            reports=self.report,
            transcripts=cast(IncidentTranscriptReader, self.reader),
            claims=providers.claims(self.claims_store),
        )

    async def add(self, event_id: str = "Ev1", conversation: ConversationReference = CONVERSATION) -> CaptureResult:
        return await capture_message(self.ports, conversation, TS, event_id=event_id)

    async def remove(self, event_id: str = "Ev2", conversation: ConversationReference = CONVERSATION) -> CaptureResult:
        return await remove_message(self.ports, conversation, TS, POSTED_AT, event_id=event_id)

    def records(self) -> tuple[TimelineEntry, ...]:
        return self.timeline.entries(INCIDENT_ID)

    def reported(self) -> tuple[TimelineEntry, ...]:
        return self.report.timeline_of(REPORT)


async def test_a_captured_message_is_one_record_and_one_report_entry() -> None:
    surface = _Surface()

    result = await surface.add()

    assert result == CaptureResult(CaptureOutcome.DONE, LINK)
    [entry] = surface.records()
    assert (entry.author, entry.text, entry.posted_at) == ("Jane Doe", "Rolled back the deploy", POSTED_AT)
    assert entry.source_message is not None and entry.source_message.message_id == TS
    assert surface.reported() == (entry,)


async def test_capturing_again_keeps_one_record_and_one_report_entry() -> None:
    surface = _Surface()

    await surface.add("Ev1")
    result = await surface.add("Ev2")

    assert result.outcome is CaptureOutcome.DONE
    assert len(surface.records()) == len(surface.reported()) == 1


async def test_removal_takes_out_the_record_and_the_report_entry() -> None:
    surface = _Surface()
    await surface.add()

    result = await surface.remove()

    assert result == CaptureResult(CaptureOutcome.DONE, LINK)
    assert surface.records() == surface.reported() == ()


async def test_removing_a_message_that_was_never_captured_succeeds() -> None:
    assert (await _Surface().remove()).outcome is CaptureOutcome.DONE


async def test_a_message_without_any_text_is_captured_as_its_link() -> None:
    """An entry needs text; the link is the message's own, so nothing is worded for its author."""
    surface = _Surface(text=" \n")

    assert (await surface.add()).outcome is CaptureOutcome.DONE
    assert [entry.text for entry in surface.records()] == [LINK]


async def test_a_conversation_without_an_incident_is_ignored() -> None:
    surface = _Surface()
    other = slack_conversation("C0GENERAL")

    added, removed = await surface.add(conversation=other), await surface.remove(conversation=other)

    assert added.outcome is removed.outcome is CaptureOutcome.IGNORED
    assert surface.records() == () and surface.report.writes == 0


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (DOWN, CaptureOutcome.LOOKUP_FAILED),
        (TIMED_OUT, CaptureOutcome.LOOKUP_FAILED),
        (OperationResult.permanent_error("two", ErrorCode.AMBIGUOUS_INCIDENT_CONVERSATION), CaptureOutcome.FAILED),
        (OperationResult.permanent_error("bad item", ErrorCode.INCIDENT_RECORD_UNREADABLE), CaptureOutcome.FAILED),
    ],
)
async def test_a_lookup_failure_says_whether_the_conversation_is_known_to_be_an_incident(
    failure: OperationResult[Incident], expected: CaptureOutcome
) -> None:
    surface = _Surface(_Incidents(failure))

    added, removed = await surface.add(), await surface.remove()

    assert added.outcome is removed.outcome is expected
    assert surface.report.writes == 0


@pytest.mark.parametrize(("failure", "expected"), [(DOWN, CaptureOutcome.FAILED), (TIMED_OUT, CaptureOutcome.UNCONFIRMED)])
async def test_a_failed_record_write_stops_before_the_report(failure: OperationResult[Any], expected: CaptureOutcome) -> None:
    surface = _Surface()
    surface.timeline.fails = failure

    added, removed = await surface.add(), await surface.remove()

    assert added == removed == CaptureResult(expected, LINK)
    assert surface.report.writes == 0


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (OperationResult.error(OperationStatus.NOT_FOUND, "gone", error_code="404"), CaptureOutcome.FAILED),
        (TIMED_OUT, CaptureOutcome.UNCONFIRMED),
    ],
)
async def test_a_failed_report_write_keeps_the_record(failure: OperationResult[Any], expected: CaptureOutcome) -> None:
    surface = _Surface()
    surface.report.fails = failure

    result = await surface.add()

    assert result == CaptureResult(expected, LINK)
    assert len(surface.records()) == 1


async def test_a_failed_report_removal_is_reported_and_the_record_stays_removed() -> None:
    surface = _Surface()
    await surface.add()
    surface.report.fails = DOWN

    result = await surface.remove()

    assert result == CaptureResult(CaptureOutcome.FAILED, LINK)
    assert surface.records() == ()


async def test_an_incident_without_a_report_keeps_the_record_and_says_so() -> None:
    surface = _Surface(incident_store_with(incident_on("C0INCIDENT", INCIDENT_ID)))

    added = await surface.add()
    assert len(surface.records()) == 1
    removed = await surface.remove()

    assert added == removed == CaptureResult(CaptureOutcome.REPORT_SKIPPED, LINK)
    assert surface.records() == () and surface.report.writes == 0


async def test_an_unreadable_message_writes_nothing_and_still_names_its_link() -> None:
    surface = _Surface()
    surface.reader.message = OperationResult.error(OperationStatus.NOT_FOUND, "gone", error_code=ErrorCode.NOT_FOUND)

    assert await surface.add() == CaptureResult(CaptureOutcome.FAILED, LINK)
    assert surface.records() == () and surface.report.writes == 0


async def test_a_removal_without_a_link_removes_the_record_and_reports_the_report() -> None:
    """The report names an entry by its link, so without one only the record can be removed."""
    surface = _Surface()
    await surface.add()
    surface.reader.link = OperationResult.error(OperationStatus.NOT_FOUND, "gone", error_code=ErrorCode.NOT_FOUND)

    assert await surface.remove() == CaptureResult(CaptureOutcome.FAILED)
    assert surface.records() == ()


async def test_a_redelivered_capture_after_a_removal_does_not_bring_the_entry_back() -> None:
    surface = _Surface()
    await surface.add("Ev1")
    await surface.remove("Ev2")

    result = await surface.add("Ev1")

    assert result.outcome is CaptureOutcome.IGNORED
    assert surface.records() == surface.reported() == ()


async def test_a_delivery_another_run_holds_is_ignored() -> None:
    surface = _Surface()
    surface.claims_store.claim("incident.response:timeline_capture:Ev1")

    assert (await surface.add("Ev1")).outcome is CaptureOutcome.IGNORED
    assert surface.records() == ()


async def test_a_failed_delivery_can_run_again() -> None:
    surface = _Surface()
    surface.timeline.fails = DOWN
    await surface.add("Ev1")
    surface.timeline.fails = None

    assert (await surface.add("Ev1")).outcome is CaptureOutcome.DONE


async def test_a_raised_error_propagates_and_frees_the_delivery() -> None:
    surface = _Surface()
    surface.reader.raises = ConnectionError("slack is unreachable")
    with pytest.raises(ConnectionError):
        await surface.add("Ev1")
    surface.reader.raises = None

    assert (await surface.add("Ev1")).outcome is CaptureOutcome.DONE
