"""Outbound messaging Protocol Slack handlers use to reply.

Handlers reach the Slack Web API only through this interface, obtained from
``SlackCommandRegistrar.reply``. Implementations classify Web API failures
into an ``OperationResult`` and never raise.

See: decisions/transport-slack.md (Errors)
"""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from contracts.operations import OperationResult


class SlackReplySender(Protocol):
    """Replies a Slack handler can send as the bot."""

    def post_message(
        self,
        *,
        channel_id: str,
        text: str,
        username: str | None = None,
        icon_url: str | None = None,
    ) -> OperationResult[None]:
        """Post a message to a channel, optionally under a custom name and avatar."""
        ...

    def post_ephemeral(self, *, channel_id: str, user_id: str, text: str) -> OperationResult[None]:
        """Post a message in a channel that only one user sees."""
        ...

    def open_view(self, *, trigger_id: str, view: dict[str, Any]) -> OperationResult[str]:
        """Open a modal view for the interaction identified by ``trigger_id``.

        Returns:
            Success carrying the opened view's id, for ``update_view``.
        """
        ...

    def push_view(self, *, trigger_id: str, view: dict[str, Any]) -> OperationResult[str]:
        """Push a modal view onto the view stack of the interaction identified by ``trigger_id``.

        Returns:
            Success carrying the pushed view's id.
        """
        ...

    def update_view(self, *, view_id: str, view: dict[str, Any], hash: str | None = None) -> OperationResult[None]:  # noqa: A002 -- Slack's parameter name
        """Replace an open modal view; ``hash`` guards against concurrent updates."""
        ...

    def update_message(
        self,
        *,
        channel_id: str,
        ts: str,
        text: str,
        attachments: Sequence[Mapping[str, Any]] = (),
        blocks: Sequence[Mapping[str, Any]] = (),
    ) -> OperationResult[None]:
        """Replace a message the bot posted, its text, legacy attachments and blocks together."""
        ...

    def permalink(self, *, channel_id: str, message_ts: str) -> OperationResult[str]:
        """Return the permanent link of a message."""
        ...

    def user_locale(self, *, user_id: str) -> OperationResult[str]:
        """Return the locale Slack names for a user (``users.info`` with ``include_locale``).

        An interaction payload names no language, so a view opened from a button asks
        here (decisions/i18n.md: a per-user lookup only through a contract). The locale is
        returned as Slack names it; matching it to a supported language is the language
        policy's job.

        Returns:
            Success carrying an IETF language tag such as ``fr-CA``; an error when the
            lookup failed or named no locale.
        """
        ...
