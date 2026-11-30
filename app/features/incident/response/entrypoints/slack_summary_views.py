"""Replies of ``/sre incident summarize``: the summary as Slack blocks, and the notices.

Every string goes through the ``incident_summary`` catalogue. No Slack SDK is imported here.
"""

import re
from typing import Any

from contracts.slack.models import CommandResponse
from features.incident.core.api import translate as t

SUMMARY_DOMAIN = "incident_summary"
_SLACK_TEXT_LIMIT = 3000  # Slack's limit on one section's text.


def summary_success_response(body: str, locale: str) -> CommandResponse:
    """Render the summary under its header with the AI disclaimer below it."""
    header = _t("result.header", locale)
    disclaimer = _t("result.disclaimer", locale)
    # Single asterisks are Slack mrkdwn bold. A header block renders the title
    # bold and larger; the plain message is the notification fallback.
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": header, "emoji": True}},
        *_mrkdwn_blocks(body),
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{disclaimer}*"}},
    ]
    return CommandResponse(message=f"{header}\n\n{body}\n\n*{disclaimer}*", ephemeral=True, blocks=blocks)


def summary_empty_response(locale: str) -> CommandResponse:
    """Say there is nothing to summarize yet."""
    return CommandResponse(message=_t("result.empty_history", locale), ephemeral=True)


def summary_unavailable_response(locale: str) -> CommandResponse:
    """Say summaries are not available on this instance."""
    return CommandResponse(message=_t("result.unavailable", locale), ephemeral=True)


def summary_error_response(locale: str) -> CommandResponse:
    """Build the generic error reply."""
    return CommandResponse(message=_t("result.error", locale), ephemeral=True)


def to_slack_mrkdwn(text: str) -> str:
    """Normalize model output into valid Slack ``mrkdwn``.

    Models occasionally emit standard/GitHub Markdown despite instructions.
    Slack does not render ``**bold**``, ``__bold__``, or ``#`` headings, and it
    shows literal ``**`` characters. This is a defensive, format-only pass:

    - ``**bold**``/``__bold__`` -> ``*bold*`` (Slack bold).
    - Markdown headings (``#``..``######``) -> a bold line.
    - Bullet markers (``-``, ``*``, ``+``, one or more ``•``) -> a single
      ``• `` prefix, collapsing duplicates like ``• •``.

    Content is never altered -- only formatting markers.
    """
    # **bold** / __bold__ -> *bold* first, so heading/bullet handling below
    # never has to reason about double-marker runs.
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    text = re.sub(r"__(.+?)__", r"*\1*", text)

    lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.lstrip()
        indent = line[: len(line) - len(stripped)]

        # Markdown heading -> bold line (drop the leading #s).
        heading = re.match(r"^#{1,6}\s+(.*)$", stripped)
        if heading:
            content = heading.group(1).strip().strip("*")
            lines.append(f"*{content}*" if content else "")
            continue

        # Collapse any run of bullet markers (-, *, +, •) into a single "• ".
        # "*" counts only when whitespace follows, so a "*bold title*" line is kept.
        bullet = re.match(r"^(?:[-+\u2022]\s*|\*\s+)+(.*)$", stripped)
        if bullet:
            content = bullet.group(1).strip()
            stripped = f"\u2022 {content}" if content else "\u2022"

        lines.append(f"{indent}{stripped}")

    return "\n".join(lines).strip()


def _mrkdwn_blocks(text: str) -> list[dict[str, Any]]:
    """Split ``text`` into section blocks, each under Slack's text limit."""
    chunks = [text[i : i + _SLACK_TEXT_LIMIT] for i in range(0, len(text), _SLACK_TEXT_LIMIT)] or [""]
    return [{"type": "section", "text": {"type": "mrkdwn", "text": chunk}} for chunk in chunks]


def _t(key: str, locale: str) -> str:
    """Translate ``key`` of the summary catalogue; the key itself is the neutral fallback (decisions/i18n.md)."""
    full_key = f"{SUMMARY_DOMAIN}.{key}"
    return t(full_key, locale, full_key)
