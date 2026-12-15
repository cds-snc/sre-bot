"""The report draft: an AI-written, filled-in copy of the incident's report, for review.

Drafting: the incident document created at channel creation is a template:
each heading is followed by guidance describing what belongs in that section.
This service reads those heading/guidance pairs through the incident core ``IncidentReport``, treats
the guidance as per-section drafting instructions, answers each one from the
incident channel transcript via the AI writing capability's
``AIWriter`` (``capabilities.ai_writing.api``), and writes the answers into a new draft document on
each run (a fresh copy of the incident report template). The incident report
created at channel creation is only ever read, never modified.

``draft_incident_document_from_conversation`` is the use case a platform
handler calls: it resolves the conversation to its incident with the incident
core command check, takes the report the record references, reads the
conversation's transcript through the incident core ``IncidentTranscriptReader``
and drafts from it.

The report, the transcript reader and the AI writer come from
``postmortem/providers.py``. AI writing is optional: when it is not set up the draft
answers ``AI_WRITING_UNAVAILABLE`` before anything is read, and the plugin declares no
AI requirement (decisions/plugins.md). The prompt is ``service/prompt.py``.

This module is deliberately free of Slack, HTTP, and Google SDK imports: it
consumes domain values and Protocols and returns an ``OperationResult`` so any
platform adapter can reuse it.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any

import structlog

from capabilities.ai_writing.api import AIWriter, FilledTemplate, TemplateField, TemplateSection
from contracts.operations import ErrorCode, OperationResult, OperationStatus
from features.incident.common.settings import get_incident_core_settings
from features.incident.core.api import (
    ConversationReference,
    DocumentField,
    DocumentSection,
    IncidentReport,
    IncidentStore,
    IncidentTranscriptReader,
    ReportReference,
    SectionDraft,
    TranscriptMessage,
    check_security_confirmation,
    find_incident_for_conversation,
    render_transcript,
)
from features.incident.postmortem import providers
from features.incident.postmortem.domain import AI_AUTHOR, DEFAULT_REPORT_PROFILE, DraftedDocument, draft_body
from features.incident.postmortem.service.prompt import AUTHORS_FIELD_LABEL, MODEL_FIELD_LABELS, build_draft_instructions
from features.incident.postmortem.settings import IncidentPostmortemSettings, get_incident_postmortem_settings

logger = structlog.get_logger()

NO_DOCUMENT_CODE = "NO_DOCUMENT"
DOCUMENT_UNREADABLE_CODE = "DOCUMENT_UNREADABLE"
EMPTY_HISTORY_CODE = "EMPTY_HISTORY"
DRAFT_UNPARSEABLE_CODE = "DRAFT_UNPARSEABLE"
NO_ANSWERS_CODE = "NO_ANSWERS"
_SECURITY_ACTION = "draft"
CREATE_FAILED_CODE = "CREATE_FAILED"


# Pull-request links as they appear in Slack messages. The model writes "PR
# 1898" in prose, so the number is mapped back to the URL somebody actually
# posted. Group 1 is the repository, kept so a PR the channel discussed without
# posting its link can still be resolved against that repository.
_PR_URL_PATTERN = re.compile(r"(https?://(?:www\.)?github\.com/[\w.-]+/[\w.-]+)/pull/(\d+)")

# "PR 1898, https://github.com/org/repo/pull/1898" -- the reference and its URL
# printed side by side. The URL is dropped, keeping the short form the document
# hyperlinks; any separator between them ("," ";" "(") goes with it.
_PR_REFERENCE_WITH_URL_PATTERN = re.compile(
    r"\bPR\s*#?(?P<number>\d+)\b[\s,;:-]*[(\[]?\s*"
    r"(?P<url>https?://(?:www\.)?github\.com/[\w.-]+/[\w.-]+/pull/(?P<url_number>\d+))"
    r"(?:\s*[)\]])?",
    re.IGNORECASE,
)

# An explicit pull-request mention in drafted prose: "PR 1898", "PR #1898",
# "pull request 1898". Only these wordings are resolved against the channel's
# repository -- a bare "#123" may be an issue, and a /pull/ URL built for an
# issue number is a broken link.
_PR_MENTION_PATTERN = re.compile(r"\b(?:PRs?|pull requests?)\s*#?(\d+)\b", re.IGNORECASE)

# Sections left for humans: a five-whys chain and a retrospective are
# judgement calls the team makes together, not something to be pre-filled from
# a transcript. They are never sent to the model and never written.
_HUMAN_ONLY_HEADING_MARKERS = (
    "five whys",
    "root cause",
    "lessons learned",
    "retrospective",
)

# Sections that read as lists rather than prose: every line is bulleted, even
# when the model returns them unmarked.
# The stamp every timeline entry must open with, e.g. "2026-09-01 19:25 EDT".
# Used to re-split a timeline the model ran together into one paragraph.
_TIMELINE_STAMP_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?:\s+[A-Z]{2,5})?\b")

_LIST_HEADING_MARKERS = (
    "action item",
    "follow-up",
    "follow up",
    "next step",
    "to-do",
    "todo",
    "timeline",
)


async def draft_incident_document_from_conversation(
    incidents: IncidentStore,
    conversation: ConversationReference,
    *,
    user_id: str,
    limit: int | None = None,
    on_started: Callable[[], None] | None = None,
    reader: IncidentTranscriptReader | None = None,
    security_confirmed: bool = False,
) -> OperationResult[DraftedDocument]:
    """Draft a filled-in copy of the report of the incident a conversation belongs to.

    Resolves the conversation to its incident and takes the report the record
    references, then reads the conversation from its start -- without this bot's
    own posts and the platform's system events -- and drafts from that transcript.

    Args:
        incidents: The incident store the caller built in its service scope.
        conversation: The conversation the command came from.
        user_id: Platform user id of the responder asking.
        limit: Maximum number of messages to read. Missing or not positive
            means the configured default; larger values are capped.
        on_started: Called once when the report is known, before the slow work
            (reading the transcript, the model call, the document writes)
            begins. Not called when there is no report.
        reader: Optional ``IncidentTranscriptReader``; defaults to the provider's.
        security_confirmed: The responder confirmed this one request for a security
            incident, or one whose flag cannot be read.

    Returns:
        The ``OperationResult`` of ``draft_incident_document`` for the report
        and the messages read; a permanent error with ``AI_WRITING_UNAVAILABLE``
        when AI writing is not set up (nothing is read), with ``NO_DOCUMENT`` when the
        conversation is no incident or its incident has no report; for a security
        incident without the responder's confirmation, ``SECURITY_CONFIRMATION_REQUIRED``,
        or ``SECURITY_FLAG_UNREADABLE`` when the flag cannot be read, and
        ``SECURITY_INCIDENT_AI_OFF`` for either when the organisation switched AI off
        for them, confirmed or not (nothing is read); any other incident lookup
        failure as classified.
    """
    log = logger.bind(operation="draft_incident_document_from_conversation", conversation_id=conversation.vendor_id)

    if not providers.ai_writer().is_available():
        log.info("incident_draft_ai_writing_unavailable")
        return OperationResult.permanent_error(
            message="AI writing is not set up, so no draft was created", error_code=ErrorCode.AI_WRITING_UNAVAILABLE
        )

    found = await find_incident_for_conversation(incidents, conversation)
    if not found.is_success and found.status is not OperationStatus.NOT_FOUND:
        log.warning("incident_draft_incident_lookup_failed", status=found.status, error_code=found.error_code)
        return OperationResult.error(
            status=found.status,
            message=found.message or "The incident could not be read",
            error_code=found.error_code,
            retry_after=found.retry_after,
        )
    incident = found.data if found.is_success else None
    report = incident.report if incident is not None else None
    if incident is None or report is None:
        return OperationResult.permanent_error(
            message="The conversation's incident has no report document",
            error_code=NO_DOCUMENT_CODE,
        )

    refusal = await _security_refusal(incidents, incident.id, user_id, confirmed=security_confirmed)
    if refusal is not None:
        return refusal

    if on_started is not None:
        on_started()

    settings = get_incident_postmortem_settings()
    reader = reader or providers.incident_transcript_reader()
    # The record's conversation is read, not the command's channel: the two are
    # the same today, and the record's stays right once several channels bind one incident.
    recorded = incident.conversation
    messages: Sequence[TranscriptMessage] = ()
    if recorded is not None:
        read = await reader.read_transcript(
            recorded,
            since=await _resolve_draft_window_start(reader, recorded, settings),
            limit=_resolve_draft_limit(limit, settings),
            exclude_own_and_system_messages=True,
        )
        # A failed read drafts from nothing, which is today's empty-history reply.
        messages = read.data if read.is_success and read.data is not None else ()

    return await draft_incident_document(report, messages)


async def _security_refusal(
    incidents: IncidentStore, incident_id: str, user_id: str, *, confirmed: bool
) -> OperationResult[DraftedDocument] | None:
    """Return a refusal unless the core security check lets this incident's conversation reach the model.

    Under ``confirm`` a security incident, or one whose flag cannot be read, waits for
    the responder's confirmation; under ``off`` it is refused for good. The flag's read
    error is logged, never returned.
    """
    check = await check_security_confirmation(
        incidents,
        incident_id,
        confirmed=confirmed,
        user_id=user_id,
        action=_SECURITY_ACTION,
        security_incident_ai=get_incident_core_settings().security_incident_ai,
    )
    if check.allowed:
        return None
    if check.switched_off:
        code, message = ErrorCode.SECURITY_INCIDENT_AI_OFF, "AI is not used for security incidents, so no draft was created"
    else:
        code = ErrorCode.SECURITY_CONFIRMATION_REQUIRED if check.failed_read is None else ErrorCode.SECURITY_FLAG_UNREADABLE
        message = "Drafting this incident's report needs the responder's security confirmation"
    log = logger.bind(operation="draft_incident_document_from_conversation", incident_id=incident_id, error_code=code)
    if check.failed_read is None:
        log.info("incident_draft_security_ai_off" if check.switched_off else "incident_draft_security_confirmation_required")
    else:
        log.warning(
            "incident_draft_security_flag_unreadable",
            status=check.failed_read.status,
            read_error_code=check.failed_read.error_code,
        )
    return OperationResult.permanent_error(message=message, error_code=code)


async def draft_incident_document(
    report: ReportReference,
    messages: Sequence[TranscriptMessage],
    *,
    reports: IncidentReport | None = None,
    ai_writer: AIWriter | None = None,
) -> OperationResult[DraftedDocument]:
    """Draft a filled-in copy of the incident report from channel history.

    Args:
        report: The incident's report. It is only ever read, never modified.
        messages: Chronologically ordered incident-channel messages -- the only
            source of facts for the drafted content.
        reports: Optional ``IncidentReport``; defaults to the provider's.
        ai_writer: Optional ``AIWriter``; defaults to the provider's.

    Returns:
        ``OperationResult`` carrying a ``DraftedDocument`` on success, or a
        classified error: ``DOCUMENT_UNREADABLE`` when the source yields no
        sections, ``EMPTY_HISTORY`` when there is no transcript to draft from,
        ``DRAFT_UNPARSEABLE`` when the model output is not usable JSON,
        ``NO_ANSWERS`` when no section could be answered, ``CREATE_FAILED``
        when the draft document cannot be created, or the AI writer's
        classified error.
    """
    log = logger.bind(
        operation="draft_incident_document",
        document_id=report.vendor_id,
        message_count=len(messages),
    )

    reports = reports or providers.incident_report()

    read = await reports.read_sections(report, DEFAULT_REPORT_PROFILE)
    sections = [s for s in (read.data or ()) if not _is_human_only(s.heading)] if read.is_success else []
    if not sections:
        log.warning("incident_draft_document_unreadable")
        return OperationResult.permanent_error(
            message="Could not read any sections from the incident document",
            error_code=DOCUMENT_UNREADABLE_CODE,
        )

    if not messages:
        log.info("incident_draft_empty_history")
        return OperationResult.permanent_error(
            message="No channel history to draft from",
            error_code=EMPTY_HISTORY_CODE,
        )

    ai_writer = ai_writer or providers.ai_writer()
    result = await ai_writer.fill_template(
        _build_source(messages),
        sections=[TemplateSection(s.heading, s.instructions) for s in sections],
        fields=[TemplateField(label) for label in MODEL_FIELD_LABELS],
        instructions=build_draft_instructions(DEFAULT_REPORT_PROFILE),
        max_output_tokens=get_incident_postmortem_settings().draft_max_output_tokens,
    )
    if result.error_code == ErrorCode.AI_WRITING_UNPARSEABLE:
        return OperationResult.permanent_error(
            message="The model did not return a parseable JSON draft",
            error_code=DRAFT_UNPARSEABLE_CODE,
        )
    if not result.is_success or result.data is None:
        log.warning(
            "incident_draft_summarizer_failed",
            status=result.status,
            error=result.message,
        )
        return OperationResult.error(
            status=result.status,
            message=result.message or "Incident draft summarizer failed",
            error_code=result.error_code,
            retry_after=result.retry_after,
        )

    filled = result.data
    if filled.truncated:
        # Keep what arrived: every run writes a fresh document, so a partial
        # draft costs nothing and beats no draft at all. The timeline is the
        # exception -- see _split_run_on_timeline.
        log.warning(
            "incident_draft_truncated_response_salvaged",
            recovered_sections=sum(1 for answer in filled.sections if answer.text),
            section_count=len(sections),
        )

    drafts = _build_drafts(sections, filled)
    _log_timeline_shape(log, filled, drafts)
    if not any(draft.is_drafted for draft in drafts):
        log.info("incident_draft_no_answers")
        return OperationResult.permanent_error(
            message="The channel history did not answer any of the document's sections",
            error_code=NO_ANSWERS_CODE,
        )

    fields = _build_fields(filled)
    # Links are resolved before the URLs are collapsed away, so a URL only the
    # model supplied still ends up hyperlinking its "PR <number>".
    links = _resolve_pr_links(messages, drafts)
    drafts = _collapse_pr_references(drafts)
    bodies = [draft_body(draft, links) for draft in drafts]
    written = (await reports.write_draft_copy(report, bodies, fields, DEFAULT_REPORT_PROFILE)).data
    if written is None:
        log.warning("incident_draft_write_failed", section_count=len(drafts))
        return OperationResult.transient_error(
            message="Failed to write the draft document",
            error_code=CREATE_FAILED_CODE,
        )

    outcome = DraftedDocument(
        document_id=written.document_id,
        created=written.created,
        partial=filled.truncated,
        drafted_headings=tuple(d.heading for d in drafts if d.is_drafted),
        unanswered_headings=tuple(d.heading for d in drafts if not d.is_drafted),
    )
    log.info(
        "incident_draft_generated",
        draft_document_id=written.document_id,
        drafted=len(outcome.drafted_headings),
        unanswered=len(outcome.unanswered_headings),
    )
    return OperationResult.success(
        data=outcome,
    )


def _log_timeline_shape(log: Any, filled: FilledTemplate, drafts: Sequence[SectionDraft]) -> None:
    """Log how many timeline entries the model returned and how many were written.

    A one-entry timeline in the finished document has two causes that are
    indistinguishable from the document itself: the model returned one entry,
    or it returned many that something here collapsed. ``model_entries``
    versus ``written_entries`` separates them.
    """
    answers = dict(zip((d.heading for d in drafts), (a.text for a in filled.sections), strict=True))
    for draft in drafts:
        if "timeline" not in draft.heading.lower() or not draft.is_drafted:
            continue

        answer = answers[draft.heading]
        log.info(
            "incident_draft_timeline_shape",
            heading=draft.heading,
            model_entries=len(answer.splitlines()),
            written_entries=len(draft.content.splitlines()),
            model_chars=len(answer),
        )


def _build_source(messages: Sequence[TranscriptMessage]) -> str:
    """Render the transcript the template is filled from, one timed line per message."""
    transcript = render_transcript(messages, time_zone=get_incident_core_settings().time_zone)
    return f"Incident channel transcript:\n{transcript}"


def _resolve_draft_limit(limit: int | None, settings: IncidentPostmortemSettings) -> int:
    """Turn the requested limit into a safe, capped message count."""
    if limit is None or limit <= 0:
        return settings.draft_default_history_limit
    return min(limit, settings.draft_max_history_limit)


async def _resolve_draft_window_start(
    reader: IncidentTranscriptReader,
    conversation: ConversationReference,
    settings: IncidentPostmortemSettings,
) -> datetime:
    """Return the start of the window to draft from.

    The window starts when the conversation did, so the draft covers the whole
    incident, and falls back to the configured default window when the reader
    cannot say or the lookup fails.
    """
    started = await reader.conversation_started_at(conversation)
    if started.is_success and started.data is not None:
        return started.data
    return _now() - timedelta(hours=settings.draft_default_since_hours)


def _now() -> datetime:
    """Return the current time, timezone-aware UTC."""
    return datetime.now(UTC)


def _split_run_on_timeline(content: str) -> str:
    """Break a timeline the model ran together into one entry per line.

    The other way a timeline collapses is a single paragraph holding every
    event, which renders as one bullet containing the whole incident. Every
    entry is required to open with a stamp, so a stamp appearing mid-line marks
    the start of the next entry. Content that is already one-per-line, and
    prose with no stamps at all, pass through untouched.
    """
    lines: list[str] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        starts = [match.start() for match in _TIMELINE_STAMP_PATTERN.finditer(line)]
        if len(starts) < 2:
            lines.append(line)
            continue

        # Cut before every stamp but the first, so any bullet marker or prose
        # ahead of the opening stamp stays with the entry it introduces. The
        # marker preceding a later stamp is left trailing on the previous
        # slice, and stripped there.
        bounds = [0, *starts[1:], len(line)]
        for begin, end in pairwise(bounds):
            if entry := line[begin:end].strip().rstrip("-*•").strip():
                lines.append(entry)
    return "\n".join(lines)


def _build_drafts(sections: Sequence[DocumentSection], filled: FilledTemplate) -> list[SectionDraft]:
    """Pair every section with its drafted content, in document order.

    A section the transcript could not answer keeps the source document's
    original instructions so the draft still tells a human what is needed.
    """
    drafts: list[SectionDraft] = []
    for section, filled_answer in zip(sections, filled.sections, strict=True):
        answer = filled_answer.text
        if answer and "timeline" in section.heading.lower():
            answer = _split_run_on_timeline(answer)
        drafts.append(
            SectionDraft(
                heading=section.heading,
                content=answer or section.instructions.strip(),
                is_drafted=bool(answer),
                as_list=_is_list_heading(section.heading),
            )
        )
    return drafts


def _build_fields(filled: FilledTemplate) -> list[DocumentField]:
    """Build the metadata values to write into the report's header block.

    The model fills what the transcript evidences -- on-call, facilitators and
    the impact/detection times. The author is always the bot: a reader needs to
    know the draft was machine-written, and the responders who spoke in the
    channel did not author this document. Fields the model left empty are
    omitted entirely, so an unestablished field keeps the template's blank line
    rather than acquiring a guess.
    """
    fields = [DocumentField(label=answer.key, value=answer.text) for answer in filled.fields if answer.text]
    fields.append(DocumentField(label=AUTHORS_FIELD_LABEL, value=AI_AUTHOR))
    return fields


def _extract_pr_links(messages: Sequence[TranscriptMessage]) -> dict[str, str]:
    """Map pull-request numbers to the URLs posted in the channel.

    Slack wraps links as ``<url|label>``; the pattern stops at the PR number so
    the label never leaks into the URL. The first link posted for a number
    wins.
    """
    links: dict[str, str] = {}
    for message in messages:
        for match in _PR_URL_PATTERN.finditer(message.text):
            links.setdefault(match.group(2), match.group(0))
    return links


def _channel_repository(messages: Sequence[TranscriptMessage]) -> str | None:
    """Return the repository the channel's pull-request links point at.

    ``None`` when the channel referenced more than one repository, because a
    number could then belong to either and a wrong link is worse than none.
    """
    repositories = {match.group(1) for message in messages for match in _PR_URL_PATTERN.finditer(message.text)}
    return repositories.pop() if len(repositories) == 1 else None


def _resolve_pr_links(
    messages: Sequence[TranscriptMessage],
    drafts: Sequence[SectionDraft],
) -> dict[str, str]:
    """Map every pull request the draft cites to a URL.

    A reference is linkable when the channel posted its URL, or when the model
    wrote the URL into the draft itself -- that one is harvested here because
    the draft's copy is about to be collapsed to "PR <number>", and it would
    otherwise be the only record of where the PR lives. Failing both, but with
    every pull-request link in the channel belonging to one repository, the URL
    is built from that repository and the cited number: a report that names a PR
    without linking it makes the reader search for it by hand.
    """
    links = _extract_pr_links(messages)
    for draft in drafts:
        for match in _PR_URL_PATTERN.finditer(draft.content):
            links.setdefault(match.group(2), match.group(0))

    repository = _channel_repository(messages)
    if repository is None:
        return links

    for draft in drafts:
        for match in _PR_MENTION_PATTERN.finditer(draft.content):
            links.setdefault(match.group(1), f"{repository}/pull/{match.group(1)}")
    return links


def _collapse_pr_references(drafts: Sequence[SectionDraft]) -> list[SectionDraft]:
    """Reduce every pull-request mention to a single "PR <number>".

    The model is told to write the short form alone, but it still pastes the URL
    beside it often enough to matter: "Opened PR 1898,
    https://github.com/org/repo/pull/1898, to add error handling" prints the
    same reference twice, once as a link and once as raw URL text. The short
    form is kept because the document hyperlinks it, so dropping the URL loses
    nothing. A URL standing on its own becomes "PR <number>" for the same
    reason -- it is the only mention, and it reads better short.
    """
    collapsed: list[SectionDraft] = []
    for draft in drafts:
        if not draft.is_drafted:
            collapsed.append(draft)
            continue

        content = _PR_REFERENCE_WITH_URL_PATTERN.sub(_drop_duplicate_url, draft.content)
        content = _PR_URL_PATTERN.sub(lambda match: f"PR {match.group(2)}", content)
        collapsed.append(replace(draft, content=_tidy_spacing(content)))
    return collapsed


def _drop_duplicate_url(match: re.Match[str]) -> str:
    """Keep "PR <number>", dropping the URL only when it names that same PR."""
    if match.group("number") != match.group("url_number"):
        # Two different pull requests side by side; neither is redundant, so
        # only the URL is shortened.
        return f"PR {match.group('number')}, PR {match.group('url_number')}"
    return f"PR {match.group('number')}"


def _tidy_spacing(text: str) -> str:
    """Repair the spacing a removed URL leaves behind."""
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([,.;:])", r"\1", text)
    return re.sub(r"\(\s*\)", "", text).strip()


def _is_human_only(heading: str) -> bool:
    """Whether a section is left for the team rather than drafted."""
    lowered = heading.lower()
    return any(marker in lowered for marker in _HUMAN_ONLY_HEADING_MARKERS)


def _is_list_heading(heading: str) -> bool:
    """Whether a section's content should render as a bulleted list."""
    lowered = heading.lower()
    return any(marker in lowered for marker in _LIST_HEADING_MARKERS)
