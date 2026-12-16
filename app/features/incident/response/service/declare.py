"""Declare: the record first, then the conversation and its binding, then the resources, invites and list row.

``declare`` serves every way an incident is declared (the Slack modal and the alert
buttons today); it names no platform. The record is the commit point
(decisions/incident-management.md): it is written first, under the id derived from the
declare's idempotency key, with the declarer as incident commander, and never rolled back. Every
later step is retriable and leaves its reference empty when it fails; the declare
continues and reports each step's outcome. Running the declare again with the same key
is the retry: the record write replays, each step is skipped when its reference is set,
and each one-time message is posted once (a claim per message). One run per incident
holds the run claim at a time; a second is refused with ``DECLARE_IN_PROGRESS``.

Steps, in order: the record; the conversation (``ensure_conversation``) and its primary
binding; the announcement and one invite of the declarer and the security, policy and
Notify management groups (each group only when its id is configured), so the declarer
is in the channel and it is announced within a few calls of the submission; then the
later phase: who is on call for the chosen placement's schedule (the on-call
capability), the report copied into the placement, the video call created and the
conversation's topic, purpose and canvas set, all at the same time; the report's and
the video call's references written to the record one at a time (each write needs the
version the last one returned); the report's placeholders filled and a second invite
of the on-call people not invited already, at the same time; then, in the
conversation and in this order, the report and video call bookmarks and links, the
severity warning, the source alert, the on-call notice when nobody on call could be
invited, and the next steps; last, the list row, written whatever failed before it
(decisions/incident-management.md, Declare). With a card projector in the ports
(``[incident_response] card_enabled``), the bookmarks stay and one pinned incident
card takes the place of those posts; the on-call notice is the card's first thread
reply, or a post of its own when there is no card.

The later phase's calls run with ``asyncio.gather(..., return_exceptions=True)``: a
call that raises does not cancel the others, since a cancelled await does not stop a
Google call already running in a worker thread (decisions/outbound-clients.md) and the
document or space it creates would go unrecorded. Every call finishes, each created
reference is written, then the first exception, in the calls' order, is raised.
Each message posted to a conversation is rendered in that conversation's
languages, read from the chat surface's language policy.

A caller may pass a ``DeclareProgress``: it is told once the declarer was invited to
the conversation, so an entry point can show the declarer the channel before the
declare returns; it is never told when there is no conversation or that invite failed.

``incident_declared`` logs the run's duration and each step's in seconds
(``duration_s``, ``<step>_duration_s``, decisions/observability.md; the later phase's
steps overlap, so they add up to more than the run) and ``announced_after_s``, the time
from the run's start to the announcement's post when this run posted it; a refused
record write logs ``record_duration_s``.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid5

import structlog

from capabilities.oncall.api import OnCallLookup, OnCallPerson, SchedulePurpose
from contracts.coordination import ClaimResult
from contracts.languages import LanguagePolicy
from contracts.operations import OperationResult
from contracts.operations.codes import ErrorCode
from features.incident.common.vocabulary import IncidentStatus, Severity
from features.incident.core.api import (
    BindingKind,
    ConversationReference,
    Incident,
    IncidentBinding,
    IncidentConversation,
    IncidentListProjection,
    IncidentReport,
    IncidentStore,
    MessageReference,
    PlacementScheduleLookup,
    ReferenceKind,
    ReportPlacement,
    ReportReference,
    VideoCall,
    VideoCallReference,
    incident_conversation_names,
)
from features.incident.response.interfaces import Claims, DeclareTexts
from features.incident.response.service.card import CardProjector
from features.incident.response.service.conversation import ensure_conversation
from features.incident.response.service.status import StageOutcome, StageResult, stage_result
from features.incident.response.settings import IncidentResponseSettings, SecurityIncidentConversation

logger = structlog.get_logger()

DECLARE_NAMESPACE = UUID("6f1c3a52-9d0e-4d61-9a3b-1f2e7c4b8a90")
"""The namespace of incident ids derived from a declare's idempotency key (uuid5); never changed."""

_DONE = StageResult(StageOutcome.DONE)
_RAISED = StageResult(StageOutcome.FAILED, reason="raised")


@dataclass(frozen=True)
class DeclareRequest:
    """What a declare asks for, from any entry point.

    Attributes:
        idempotency_key: The entry point's key for this declare (the Slack view, the alert
            message, the HTTP Idempotency-Key with its caller); the incident id derives from it.
        title: Short name of the incident.
        security_incident: Whether it is declared a security incident.
        declarer: The chat account id of the person declaring.
        declared_at: When it was declared, timezone-aware.
        severity: The severity chosen at declare, ``None`` when not rated yet.
        placement: The report placement chosen (a product folder), ``None`` for the default folder.
        policy_help: Whether policy help was asked for; invites the policy group, never stored.
        source_alert: The alert message it was declared from.
    """

    idempotency_key: str
    title: str
    security_incident: bool
    declarer: str
    declared_at: datetime
    severity: Severity | None = None
    placement: ReportPlacement | None = None
    policy_help: bool = False
    source_alert: MessageReference | None = None


@dataclass(frozen=True)
class ChatSurface:
    """The chat platform declare creates the conversation on, its tenant, and the languages each conversation is written in."""

    conversations: IncidentConversation
    tenant: str
    languages: LanguagePolicy


@dataclass(frozen=True)
class DeclarePorts:
    """The ports a declare writes and reads through.

    ``chat`` is ``None`` on an instance without a chat platform; ``cards`` is ``None``
    while the incident card is off, and declare then makes its separate posts.
    """

    incidents: IncidentStore
    reports: IncidentReport
    video_calls: VideoCall
    projection: IncidentListProjection
    claims: Claims
    schedules: PlacementScheduleLookup
    oncall: OnCallLookup
    chat: ChatSurface | None
    cards: CardProjector | None = None


@dataclass(frozen=True)
class DeclarePolicy:
    """The organisation's declare choices, read from ``[incident_response]``; an empty id means none.

    ``conversation_name_attempts`` is ``[incident_core]``'s bound on the conversation's candidate names.
    """

    initial_status: IncidentStatus
    production: bool
    announcement_channel_id: str
    security_group_id: str
    admin_group_id: str
    security_incident_conversation: SecurityIncidentConversation
    policy_group_id: str
    notify_management_group_id: str
    notify_management_placement_id: str
    conversation_name_attempts: int

    @classmethod
    def from_settings(
        cls, settings: IncidentResponseSettings, *, production: bool, conversation_name_attempts: int
    ) -> DeclarePolicy:
        """Build the policy from the response slice and core's name bound; ``production`` names conversations without ``-dev``."""
        return cls(
            initial_status=settings.initial_status,
            production=production,
            announcement_channel_id=settings.announcement_channel_id,
            security_group_id=settings.security_group_id,
            admin_group_id=settings.admin_group_id,
            security_incident_conversation=settings.security_incident_conversation,
            policy_group_id=settings.policy_group_id,
            notify_management_group_id=settings.notify_management_group_id,
            notify_management_placement_id=settings.notify_management_placement_id,
            conversation_name_attempts=conversation_name_attempts,
        )


class DeclareProgress(Protocol):
    """Told how a declare is going while it runs, by the entry point that started it."""

    async def joined(self, incident: Incident) -> None:
        """The declarer was invited to ``incident``'s conversation; told once per run, never when that invite failed."""
        ...


@dataclass(frozen=True)
class Declared:
    """A committed declare: the incident as stored and each step's outcome.

    ``created`` is False when the record already existed (a retry). ``on_call`` is
    skipped with a reason when there was no placement or no schedule.
    """

    incident: Incident
    created: bool
    conversation: StageResult
    on_call: StageResult
    report: StageResult
    video_call: StageResult
    messages: StageResult
    invites: StageResult
    list_row: StageResult


def incident_id_for(idempotency_key: str) -> str:
    """The incident id a declare under ``idempotency_key`` writes: the same key always gives the same id."""
    return str(uuid5(DECLARE_NAMESPACE, idempotency_key))


def declare_claim_key(incident_id: str) -> str:
    """The run claim of one incident's declare."""
    return f"incident:declare:{incident_id}"


async def declare(
    request: DeclareRequest,
    ports: DeclarePorts,
    policy: DeclarePolicy,
    texts: DeclareTexts,
    progress: DeclareProgress | None = None,
) -> OperationResult[Declared]:
    """Declare an incident, or retry a declare under the same key.

    Args:
        request: What is declared.
        ports: The stores and systems written through.
        policy: The organisation's declare choices.
        texts: The words of every message, rendered by the caller.
        progress: Told once the declarer was invited to the conversation; never when that invite failed.

    Returns:
        The committed declare with each step's outcome; ``DECLARE_IN_PROGRESS`` while
        another run holds the incident; the record write's failure with nothing written.
    """
    incident_id = incident_id_for(request.idempotency_key)
    run_key = declare_claim_key(incident_id)
    run = await ports.claims.claim(run_key)
    if run.result is not ClaimResult.NEW or run.claim_token is None:
        logger.info("incident_declare_in_progress", incident_id=incident_id)
        return OperationResult.transient_error(
            "This incident's declare is already running", error_code=ErrorCode.DECLARE_IN_PROGRESS
        )
    try:
        return await _run(incident_id, request, ports, policy, texts, progress)
    finally:
        await ports.claims.release(run_key, run.claim_token)


async def _run(
    incident_id: str,
    request: DeclareRequest,
    ports: DeclarePorts,
    policy: DeclarePolicy,
    texts: DeclareTexts,
    progress: DeclareProgress | None,
) -> OperationResult[Declared]:
    new = Incident(
        id=incident_id,
        title=request.title,
        status=policy.initial_status,
        declared_by=request.declarer,
        declared_at=request.declared_at,
        security_incident=request.security_incident,
        incident_commander=request.declarer,
        severity=request.severity,
        source_alert=request.source_alert,
    )
    clock = _Clock()
    written = await ports.incidents.create(new)
    clock.lap("record")
    if not written.is_success or written.data is None:
        logger.warning(
            "incident_declare_record_failed",
            incident_id=incident_id,
            status=written.status.value,
            record_duration_s=clock.seconds("record"),
        )
        return OperationResult.error(
            status=written.status,
            message=written.message or "The incident could not be recorded",
            error_code=written.error_code,
            retry_after=written.retry_after,
        )
    incident = written.data
    created = incident == new
    step = _Steps(incident, request, ports, policy, texts, clock)

    conversation = await step.conversation()
    clock.lap("conversation")
    announced_early, invited_early = await step.early(progress)
    clock.lap("messages")
    # The later phase runs in the listener until the queue exists. TODO(TASK-165.2.5): move it onto the queue.
    later = await step.later()
    clock.restart()
    messages, invites = _combined(announced_early, later.messages), _combined(invited_early, later.invites)
    list_row = stage_result(await ports.projection.append_row(step.incident))
    clock.lap("list_row")
    announced = {} if step.announced_after_s is None else {"announced_after_s": step.announced_after_s}

    logger.info(
        "incident_declared",
        incident_id=incident_id,
        created=created,
        conversation=conversation.outcome.value,
        on_call=later.on_call.outcome.value,
        report=later.report.outcome.value,
        video_call=later.video_call.outcome.value,
        messages=messages.outcome.value,
        invites=invites.outcome.value,
        list_row=list_row.outcome.value,
        **clock.fields(),
        **announced,
    )
    return OperationResult.success(
        Declared(
            incident=step.incident,
            created=created,
            conversation=conversation,
            on_call=later.on_call,
            report=later.report,
            video_call=later.video_call,
            messages=messages,
            invites=invites,
            list_row=list_row,
        )
    )


class _Clock:
    """One run's step durations, in seconds with millisecond precision.

    ``lap`` closes the step that ran since the previous lap; a step timed inside it with
    ``took`` counts on its own and not in the lap. A step awaited through ``timed`` counts
    its own time whatever else runs at once, and ``restart`` leaves that time out of
    the next lap. A step lapped or timed twice (the messages and invites of both
    phases) adds both. A step that did not run logs 0.0.
    """

    _STEPS = ("record", "conversation", "on_call", "report", "video_call", "messages", "invites", "list_row")

    def __init__(self) -> None:
        self._start = time.perf_counter()
        self._mark = self._start
        self._inner = 0.0
        self._seconds: dict[str, float] = {}

    def lap(self, step: str) -> None:
        now = time.perf_counter()
        self._seconds[step] = self._seconds.get(step, 0.0) + now - self._mark - self._inner
        self._mark = now
        self._inner = 0.0

    def took(self, step: str, started: float) -> None:
        elapsed = time.perf_counter() - started
        self._seconds[step] = self._seconds.get(step, 0.0) + elapsed
        self._inner += elapsed

    async def timed[T](self, step: str, work: Awaitable[T]) -> T:
        """Await ``work`` and add the time it took to ``step``."""
        started = time.perf_counter()
        try:
            return await work
        finally:
            self._seconds[step] = self._seconds.get(step, 0.0) + time.perf_counter() - started

    def restart(self) -> None:
        """Start the next lap now; what ran since the last lap was timed with ``timed``."""
        self._mark = time.perf_counter()
        self._inner = 0.0

    def since_start(self) -> float:
        return _rounded(time.perf_counter() - self._start)

    def seconds(self, step: str) -> float:
        return _rounded(self._seconds.get(step, 0.0))

    def fields(self) -> dict[str, float]:
        """The run's ``duration_s`` and every step's ``<step>_duration_s``, for the declared event."""
        return {"duration_s": self.since_start()} | {f"{step}_duration_s": self.seconds(step) for step in self._STEPS}


@dataclass(frozen=True)
class _Later:
    """The later phase's outcomes."""

    on_call: StageResult
    report: StageResult
    video_call: StageResult
    messages: StageResult
    invites: StageResult


class _Steps:
    """One declare run's steps over the incident as last written."""

    def __init__(
        self,
        incident: Incident,
        request: DeclareRequest,
        ports: DeclarePorts,
        policy: DeclarePolicy,
        texts: DeclareTexts,
        clock: _Clock,
    ) -> None:
        self.incident = incident
        self.announced_after_s: float | None = None
        self._clock = clock
        self._request = request
        self._ports = ports
        self._policy = policy
        self._texts = texts
        self._new_report = False
        self._new_video_call = False
        self._declarer_invited = False
        self._invited: list[str] = []

    async def conversation(self) -> StageResult:
        """Find or create the conversation and bind it as the primary; skipped without a chat platform."""
        chat = self._ports.chat
        if chat is None:
            return StageResult(StageOutcome.SKIPPED, reason="no_chat_platform")
        if self.incident.conversation is not None:
            return _DONE
        names = incident_conversation_names(
            self.incident.title,
            self.incident.declared_at.date(),
            production=self._policy.production,
            attempts=self._policy.conversation_name_attempts,
        )
        ensured = await ensure_conversation(
            self.incident,
            incidents=self._ports.incidents,
            conversations=chat.conversations,
            claims=self._ports.claims,
            names=names,
            tenant=chat.tenant,
            private=self._private(),
        )
        if not ensured.is_success or ensured.data is None:
            return stage_result(ensured)
        found = ensured.data
        binding = IncidentBinding(
            incident_id=self.incident.id,
            kind=BindingKind.CHAT_CONVERSATION,
            system=found.system,
            tenant=found.tenant,
            vendor_id=found.vendor_id,
            primary=True,
            bound_by=self._request.declarer,
            bound_at=self._request.declared_at,
            url=found.url,
        )
        return self._keep(await self._ports.incidents.attach_conversation(self.incident.id, binding))

    async def on_call(self) -> tuple[tuple[OnCallPerson, ...], StageResult]:
        """Ask the on-call capability who is on call for the placement's schedule; nobody when it cannot say.

        People are asked for only once the schedule's source has answered ``on_call`` for it: a
        point-of-contact schedule, or a purpose that cannot be read, invites nobody (decisions/oncall.md).
        """
        placement = self._request.placement
        if placement is None:
            return (), StageResult(StageOutcome.SKIPPED, reason="no_placement")
        schedule = await self._ports.schedules.schedule_for(placement)
        if not schedule.is_success:
            return (), stage_result(schedule)
        if schedule.data is None:
            return (), StageResult(StageOutcome.SKIPPED, reason="no_schedule")
        reference = schedule.data
        purpose = await self._ports.oncall.schedule_purpose(reference)
        if not purpose.is_success or purpose.data is None:
            logger.warning(
                "incident_declare_on_call_failed",
                incident_id=self.incident.id,
                schedule_system=reference.system,
                schedule_id=reference.id,
                error_code=purpose.error_code,
            )
            return (), stage_result(purpose)
        if purpose.data is not SchedulePurpose.ON_CALL:
            logger.info(
                "incident_declare_on_call_skipped",
                incident_id=self.incident.id,
                schedule_system=reference.system,
                schedule_id=reference.id,
                purpose=purpose.data.value,
                reason="not_on_call_purpose",
            )
            return (), StageResult(StageOutcome.SKIPPED, reason="not_on_call_purpose")
        people = await self._ports.oncall.on_call_now(reference)
        if not people.is_success or people.data is None:
            logger.warning("incident_declare_on_call_failed", incident_id=self.incident.id, error_code=people.error_code)
            return (), stage_result(people)
        return people.data, _DONE

    async def later(self) -> _Later:
        """Run the independent calls at once, write the references one at a time, then post in order.

        A call that raised counts as failed and every follower step the other results allow
        still runs (the report stored is filled, the channel's posts are made); the first
        exception is raised after them. A retry skips what the record already names, so
        work left undone here would never be done.
        """
        clock = self._clock
        found, copied, created, set_up = await asyncio.gather(
            clock.timed("on_call", self.on_call()),
            clock.timed("report", self._copy_report()),
            clock.timed("video_call", self._create_video_call()),
            clock.timed("messages", self._set_up()),
            return_exceptions=True,
        )
        report = await clock.timed("report", self._store_report(copied))
        video_call = await clock.timed("video_call", self._store_video_call(created))
        people, on_call = ((), _RAISED) if isinstance(found, BaseException) else found
        filled, invites = await asyncio.gather(
            clock.timed("report", self._fill_report(report, people)),
            clock.timed("invites", self._invite_on_call_people(people)),
            return_exceptions=True,
        )
        messages = await clock.timed("messages", self._posts([_RAISED] if isinstance(set_up, BaseException) else set_up, on_call))
        _raise_first(found, copied, created, set_up, filled, invites)
        return _Later(
            on_call=on_call,
            report=_settled(filled),
            video_call=video_call,
            messages=messages,
            invites=_settled(invites),
        )

    async def _copy_report(self) -> OperationResult[ReportReference] | None:
        """Copy the report into the placement; ``None`` when the record names one."""
        if self.incident.report is not None:
            return None
        return await self._ports.reports.create_from_template(self.incident.title, self._request.placement)

    async def _create_video_call(self) -> OperationResult[VideoCallReference] | None:
        """Create the video call; ``None`` when the record names one."""
        if self.incident.video_call is not None:
            return None
        return await self._ports.video_calls.create()

    async def _store_report(self, copied: OperationResult[ReportReference] | None | BaseException) -> StageResult:
        """Write the copied report's reference to the record; nothing when the copy failed or raised."""
        if copied is None:
            return _DONE
        if isinstance(copied, BaseException):
            return _RAISED
        if not copied.is_success or copied.data is None:
            return stage_result(copied)
        stored = self._keep(await self._ports.incidents.set_reference(self.incident.id, ReferenceKind.REPORT, copied.data))
        self._new_report = stored.outcome is StageOutcome.DONE
        return stored

    async def _store_video_call(self, created: OperationResult[VideoCallReference] | None | BaseException) -> StageResult:
        """Write the created video call's reference to the record; nothing when the create failed or raised."""
        if created is None:
            return _DONE
        if isinstance(created, BaseException):
            return _RAISED
        if not created.is_success or created.data is None:
            return stage_result(created)
        stored = self._keep(await self._ports.incidents.set_reference(self.incident.id, ReferenceKind.VIDEO_CALL, created.data))
        self._new_video_call = stored.outcome is StageOutcome.DONE
        return stored

    async def _fill_report(self, stored: StageResult, people: tuple[OnCallPerson, ...]) -> StageResult:
        """Fill the placeholders of the report this run stored, naming the on-call people."""
        report = self.incident.report
        if not self._new_report or report is None:
            return stored
        values = self._texts.report_placeholders(self.incident, self.incident.conversation, people)
        return stage_result(await self._ports.reports.replace_placeholders(report, values))

    async def _set_up(self) -> list[StageResult] | None:
        """Set the conversation's topic, purpose and canvas at once; ``None`` without a conversation."""
        chat = self._ports.chat
        conversation = self.incident.conversation
        if chat is None or conversation is None:
            return None
        talk = chat.conversations
        texts = self._texts
        incident = self.incident
        set_up = await _all(
            talk.set_topic(conversation, texts.topic(incident)),
            talk.set_purpose(conversation, texts.purpose(incident)),
            talk.create_canvas(conversation, texts.canvas(incident)),
        )
        return [stage_result(result) for result in set_up]

    async def early(self, progress: DeclareProgress | None) -> tuple[StageResult, StageResult]:
        """Announce the incident and invite the declarer and the groups, then tell ``progress``; skipped without a conversation."""
        chat = self._ports.chat
        conversation = self.incident.conversation
        if chat is None or conversation is None:
            skipped = StageResult(StageOutcome.SKIPPED, reason="no_conversation")
            return skipped, skipped
        talk = chat.conversations
        incident = self.incident
        announced = StageResult(StageOutcome.SKIPPED, reason="no_announcement_channel")
        if self._policy.announcement_channel_id:
            channel = ConversationReference(
                system=conversation.system, tenant=conversation.tenant, vendor_id=self._policy.announcement_channel_id
            )
            languages = _languages(chat, channel)
            announcement = (
                self._texts.private_announcement(incident, languages)
                if self._private()
                else self._texts.announcement(incident, conversation, languages)
            )
            announced = await self._once("announcement", lambda: talk.post(channel, announcement))
            if announced.outcome is StageOutcome.DONE:
                self.announced_after_s = self._clock.since_start()
        started = time.perf_counter()
        invites = await self._invite_declarer_and_groups(talk, conversation)
        self._clock.took("invites", started)
        if progress is not None and self._declarer_invited:
            await progress.joined(incident)
        return announced, invites

    async def _invite_on_call_people(self, people: tuple[OnCallPerson, ...]) -> StageResult:
        """Invite the on-call people not invited already; skipped without a conversation."""
        chat = self._ports.chat
        conversation = self.incident.conversation
        if chat is None or conversation is None:
            return StageResult(StageOutcome.SKIPPED, reason="no_conversation")
        return await self._invite_on_call(chat.conversations, conversation, people)

    async def _posts(self, set_up: list[StageResult] | None, on_call: StageResult) -> StageResult:
        """Link and post in the conversation, one at a time in a fixed order; skipped without a conversation."""
        chat = self._ports.chat
        conversation = self.incident.conversation
        if chat is None or conversation is None or set_up is None:
            return StageResult(StageOutcome.SKIPPED, reason="no_conversation")
        talk = chat.conversations
        texts = self._texts
        incident = self.incident
        here = _languages(chat, conversation)
        results = list(set_up)
        cards = self._ports.cards
        if cards is not None:
            results.extend(await self._card(cards, talk, conversation, on_call, here))
            return _first_failure(results)
        if self._new_report and incident.report is not None and incident.report.url:
            results.append(stage_result(await talk.add_bookmark(conversation, texts.report_bookmark(), incident.report.url)))
            results.append(stage_result(await talk.post(conversation, texts.report_posted(incident.report, here))))
        if self._new_video_call and incident.video_call is not None and incident.video_call.url:
            link = incident.video_call.url
            results.append(stage_result(await talk.add_bookmark(conversation, texts.video_call_bookmark(), link)))
            results.append(stage_result(await talk.post(conversation, texts.video_call_posted(incident.video_call, here))))
        warning = texts.severity_warning(incident, here)
        if warning is not None:
            results.append(await self._once("severity_warning", lambda: talk.post(conversation, warning)))
        alert = incident.source_alert
        if alert is not None:
            results.append(await self._once("source_alert", lambda: self._post_source_alert(talk, conversation, alert, here)))
        if on_call.outcome is not StageOutcome.DONE:
            notice = texts.on_call_unavailable(incident, here)
            results.append(await self._once("on_call_unavailable", lambda: talk.post(conversation, notice)))
        steps = texts.next_steps(incident, here)
        results.append(await self._once("next_steps", lambda: talk.post(conversation, steps)))
        return _first_failure(results)

    async def _card(
        self,
        cards: CardProjector,
        talk: IncidentConversation,
        conversation: ConversationReference,
        on_call: StageResult,
        here: tuple[str, ...],
    ) -> list[StageResult]:
        """Add the bookmarks, then post and pin the card; the on-call notice is its first thread reply."""
        texts = self._texts
        incident = self.incident
        results: list[StageResult] = []
        if self._new_report and incident.report is not None and incident.report.url:
            results.append(stage_result(await talk.add_bookmark(conversation, texts.report_bookmark(), incident.report.url)))
        if self._new_video_call and incident.video_call is not None and incident.video_call.url:
            link = incident.video_call.url
            results.append(stage_result(await talk.add_bookmark(conversation, texts.video_call_bookmark(), link)))
        alert_url = incident.source_alert.url if incident.source_alert is not None else None
        if alert_url:
            bookmark = texts.source_alert_bookmark()
            results.append(await self._once("source_alert", lambda: talk.add_bookmark(conversation, bookmark, alert_url)))
        card = await cards.ensure(incident)
        results.append(stage_result(card))
        if on_call.outcome is not StageOutcome.DONE:
            notice = texts.on_call_unavailable(incident, here)
            thread = card.data if card.is_success else None
            results.append(await self._once("on_call_unavailable", lambda: talk.post(conversation, notice, thread=thread)))
        return results

    async def _post_source_alert(
        self,
        talk: IncidentConversation,
        conversation: ConversationReference,
        alert: MessageReference,
        languages: tuple[str, ...],
    ) -> OperationResult[None]:
        if alert.url:
            bookmarked = await talk.add_bookmark(conversation, self._texts.source_alert_bookmark(), alert.url)
            if not bookmarked.is_success:
                return bookmarked
        posted = await talk.post(conversation, self._texts.source_alert_posted(alert, languages))
        return OperationResult.success() if posted.is_success else _as_none(posted)

    async def _invite_declarer_and_groups(self, talk: IncidentConversation, conversation: ConversationReference) -> StageResult:
        """Invite the declarer and each configured group's members in one call, each account once."""
        results: list[StageResult] = []
        accounts: list[str] = [self._request.declarer]
        for group_id in self._groups():
            members = await talk.group_members(conversation, group_id)
            if not members.is_success:
                logger.warning("incident_declare_group_read_failed", incident_id=self.incident.id, group_id=group_id)
            results.append(stage_result(members))
            accounts.extend(members.data or ())
        accounts = _unique(accounts)
        invited = stage_result(await talk.invite(conversation, accounts))
        self._declarer_invited = invited.outcome is StageOutcome.DONE
        if self._declarer_invited:
            self._invited = accounts
        results.append(invited)
        return _first_failure(results)

    async def _invite_on_call(
        self, talk: IncidentConversation, conversation: ConversationReference, people: tuple[OnCallPerson, ...]
    ) -> StageResult:
        """Invite the on-call people the early invite did not include, in one call; no call when there is nobody left."""
        results: list[StageResult] = []
        on_call_ids, by_email = _on_call_accounts(people, conversation)
        accounts = list(on_call_ids)
        if by_email:
            found = await talk.account_ids_for(conversation, by_email)
            results.append(stage_result(found))
            accounts.extend(found.data or ())
        remaining = [account for account in _unique(accounts) if account not in self._invited]
        if remaining:
            results.append(stage_result(await talk.invite(conversation, remaining)))
        return _first_failure(results)

    def _private(self) -> bool:
        """Whether this incident's conversation is private: a security incident where the organisation configured it so."""
        configured = self._policy.security_incident_conversation is SecurityIncidentConversation.PRIVATE
        return self.incident.security_incident and configured

    def _groups(self) -> list[str]:
        """The configured groups this incident invites: security and administrators, policy help, Notify placement."""
        policy = self._policy
        placement = self._request.placement
        groups: list[str] = []
        if self.incident.security_incident:
            groups.extend(group_id for group_id in (policy.security_group_id, policy.admin_group_id) if group_id)
        if self._request.policy_help and policy.policy_group_id:
            groups.append(policy.policy_group_id)
        notify = (
            placement is not None
            and policy.notify_management_placement_id
            and placement.vendor_id == policy.notify_management_placement_id
        )
        if notify and policy.notify_management_group_id:
            groups.append(policy.notify_management_group_id)
        return groups

    async def _once[T](self, kind: str, post: Callable[[], Awaitable[OperationResult[T]]]) -> StageResult:
        """Post one message once per incident: claimed before, completed on success, released on failure."""
        claims = self._ports.claims
        key = f"incident:declare_message:{self.incident.id}:{kind}"
        claimed = await claims.claim(key)
        if claimed.result is not ClaimResult.NEW or claimed.claim_token is None:
            return StageResult(StageOutcome.SKIPPED, reason="already_posted")
        result = stage_result(await post())
        if result.outcome is StageOutcome.DONE:
            await claims.complete(key, {"posted": True}, claimed.claim_token)
        else:
            await claims.release(key, claimed.claim_token)
        return result

    def _keep(self, written: OperationResult[Incident]) -> StageResult:
        """Keep the incident as a write returned it; a failed write keeps the last one."""
        if written.is_success and written.data is not None:
            self.incident = written.data
        return stage_result(written)


def _languages(chat: ChatSurface, conversation: ConversationReference) -> tuple[str, ...]:
    """The languages, in order, of a message posted to ``conversation``."""
    return chat.languages.shared_languages(
        system=conversation.system, tenant=conversation.tenant, conversation_id=conversation.vendor_id
    )


def _on_call_accounts(people: Sequence[OnCallPerson], conversation: ConversationReference) -> tuple[list[str], list[str]]:
    """Split the on-call people into accounts on the conversation's platform and emails to resolve."""
    platform = conversation.system.value
    accounts: list[str] = []
    emails: list[str] = []
    for person in people:
        account = person.account
        if account is not None and account.platform == platform and account.tenant in (None, conversation.tenant):
            accounts.append(account.account_id)
        elif person.email:
            emails.append(person.email)
    return accounts, emails


def _unique(account_ids: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(account_id for account_id in account_ids if account_id))


def _rounded(seconds: float) -> float:
    return round(max(seconds, 0.0), 3)


def _combined(first: StageResult, second: StageResult) -> StageResult:
    """One stage's outcome over both phases: the first failure, else done when either was done, else the later skip."""
    failed = _first_failure((first, second))
    if failed.outcome is StageOutcome.FAILED or StageOutcome.DONE in (first.outcome, second.outcome):
        return failed
    return second


async def _all[T](*work: Awaitable[T]) -> list[T]:
    """Await every call at once; once all finished, raise the first exception in order, else return the results."""
    settled = await asyncio.gather(*work, return_exceptions=True)
    _raise_first(*settled)
    return [_settled(result) for result in settled]


def _raise_first(*settled: object) -> None:
    """Raise the first exception among gathered results, in the order they were gathered."""
    for result in settled:
        if isinstance(result, BaseException):
            raise result


def _settled[T](result: T | BaseException) -> T:
    """A gathered result, or its exception raised."""
    if isinstance(result, BaseException):
        raise result
    return result


def _first_failure(results: Sequence[StageResult]) -> StageResult:
    return next((result for result in results if result.outcome is StageOutcome.FAILED), _DONE)


def _as_none[T](result: OperationResult[T]) -> OperationResult[None]:
    return OperationResult.error(
        status=result.status, message=result.message or "", error_code=result.error_code, retry_after=result.retry_after
    )
