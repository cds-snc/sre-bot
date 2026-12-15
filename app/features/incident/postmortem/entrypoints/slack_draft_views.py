"""Replies, notices and wording for the report draft's Slack entry point; the only draft module that translates.

The handlers in ``entrypoints/slack_draft.py`` render every reply and notice through
the builders here, from the ``draft.*`` keys of the ``incident_postmortem`` catalogue.
No Slack SDK is imported here.
"""

from typing import Any

import structlog

from contracts.operations import ErrorCode
from contracts.slack.models import CommandPayload, CommandResponse
from contracts.slack.reply import SlackReplySender
from features.incident.postmortem.domain import DraftedDocument
from features.incident.postmortem.entrypoints.texts import DOMAIN, text
from features.incident.postmortem.service.report import (
    DOCUMENT_UNREADABLE_CODE,
    EMPTY_HISTORY_CODE,
    NO_ANSWERS_CODE,
    NO_DOCUMENT_CODE,
)

# The catalogue keys of the draft, under the postmortem domain.
DRAFT_DOMAIN = f"{DOMAIN}.draft"

_ERROR_KEYS = {
    NO_DOCUMENT_CODE: "draft.result.no_document",
    DOCUMENT_UNREADABLE_CODE: "draft.result.unreadable",
    EMPTY_HISTORY_CODE: "draft.result.empty_history",
    NO_ANSWERS_CODE: "draft.result.no_answers",
    ErrorCode.AI_WRITING_UNAVAILABLE: "draft.result.unavailable",
    ErrorCode.SECURITY_INCIDENT_AI_OFF: "draft.result.security_off",
}


def notify_working(
    reply: SlackReplySender,
    channel_id: str,
    payload: CommandPayload,
    locale: str,
    log: structlog.stdlib.BoundLogger,
) -> None:
    """Tell the invoker the draft is being written, before the slow work starts.

    Ephemeral, so only they see it. A failure here must never fail the command:
    a missing progress note is a far smaller problem than a lost draft.
    """
    posted = reply.post_ephemeral(channel_id=channel_id, user_id=payload.user_id, text=text("draft.result.working", locale))
    if not posted.is_success:
        log.warning("incident_draft_progress_notice_failed", error=posted.message, error_code=posted.error_code)


def draft_success_response(outcome: DraftedDocument | None, locale: str) -> CommandResponse:
    """Render the one-line confirmation, linking the new draft."""
    if outcome is None:
        return draft_error_response(locale)

    url = f"https://docs.google.com/document/d/{outcome.document_id}/edit"
    # Worth saying when partial: later sections are missing because the response ran
    # out, not because the channel had nothing to say about them.
    key = "draft.result.partial" if outcome.partial else "draft.result.header"
    # The catalogue writes the link as {{url}}; replacing it here covers both the
    # translated text and the neutral key fallback.
    return CommandResponse(message=text(key, locale, url=url).replace("{{url}}", url), ephemeral=True)


def render_error(
    error_code: str | None,
    locale: str,
    log: structlog.stdlib.BoundLogger,
    result: Any,
) -> CommandResponse:
    """Map service error codes onto localized ephemeral notices."""
    key = _ERROR_KEYS.get(error_code) if error_code is not None else None
    if key is not None:
        return CommandResponse(message=text(key, locale), ephemeral=True)

    log.warning(
        "incident_draft_service_error",
        status=getattr(result, "status", None),
        error_code=error_code,
        error=getattr(result, "message", None),
    )
    return draft_error_response(locale)


def draft_error_response(locale: str) -> CommandResponse:
    """Build the generic ephemeral error response."""
    return CommandResponse(message=text("draft.result.error", locale), ephemeral=True)
