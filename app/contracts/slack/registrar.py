"""Registrar Protocol features use to attach Slack handlers.

The ``register_slack_commands`` hookspec hands features this Protocol, never
the Slack SDK runtime (the Bolt app or the platform provider). Through it a
feature registers commands, and native Bolt listeners for block actions,
legacy attachment actions, view submissions and Slack events.

See: decisions/platform-entrypoints.md, decisions/transport-slack.md
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any, Protocol

from contracts.services import ServiceScopeOpener
from contracts.slack.models import Argument, CommandPayload, CommandResponse
from contracts.slack.reply import SlackReplySender


class SlackCommandRegistrar(Protocol):
    """Registers hierarchical Slack commands and exposes the reply interface."""

    @property
    def reply(self) -> SlackReplySender:
        """Interface handlers use to post messages and open views."""
        ...

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        """Opens a per-invocation service scope for a handler to resolve contracts in."""
        ...

    def register_command(
        self,
        command: str,
        handler: Callable[..., CommandResponse] | None,
        description: str = "",
        description_key: str | None = None,
        usage_hint: str = "",
        examples: list[str] | None = None,
        example_keys: list[str] | None = None,
        parent: str | None = None,
        legacy_mode: bool = False,
        arguments: list[Argument] | None = None,
        schema: type[Any] | None = None,
        argument_mapper: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        fallback_handler: Callable[[CommandPayload], CommandResponse] | None = None,
    ) -> None:
        """Register a command, creating intermediate nodes for a dotted ``parent``.

        Args:
            command: Command name (e.g., "aws", "test-connection").
            handler: Handler returning a ``CommandResponse``; ``None`` for a
                grouping node whose help is generated.
            description: English description (fallback if translation unavailable).
            description_key: i18n translation key for the description.
            usage_hint: Usage string (e.g., "<account_id>").
            examples: Example argument strings.
            example_keys: Translation keys for the examples.
            parent: Dot notation parent path (e.g., "sre.dev").
            legacy_mode: If True, bypass automatic help interception.
            arguments: Argument definitions for parsing.
            schema: Pydantic schema validating the parsed arguments.
            argument_mapper: Transforms parsed arguments into schema fields.
            fallback_handler: Called when the command expects arguments but none are given.
        """
        ...

    def register_block_action(
        self, action_id: str, listener: Callable[..., object], *, legacy_action_ids: Sequence[str] = ()
    ) -> None:
        """Register a native Bolt listener for one block action.

        The listener takes Bolt's own arguments by name (``ack``, ``body``,
        ``client``, ``respond``, ...), acks first, then does its work.

        Args:
            action_id: Exact ``action_id``, starting with the plugin's
                entry-point name (e.g. "incident.postmortem.approve").
            listener: The Bolt listener.
            legacy_action_ids: Ids already posted in Slack messages that this
                listener also answers; exempt from the prefix and removed by the
                legacy contract task (decisions/transport-slack.md).

        Raises:
            ValueError: An id is blank or already registered as a block or
                attachment action, or the primary id lacks the plugin's prefix;
                this aborts boot.
        """
        ...

    def register_attachment_action(
        self,
        callback_id: str,
        listener: Callable[..., object],
        *,
        legacy_callback_ids: Sequence[str] = (),
        legacy_callback_values: Mapping[str, Collection[str]] | None = None,
    ) -> None:
        """Register a native Bolt listener for one legacy attachment's buttons (``interactive_message``).

        The listener takes Bolt's own arguments by name and acks first, as a
        block-action listener does.

        Args:
            callback_id: Exact attachment ``callback_id``, starting with the
                plugin's entry-point name (e.g. "incident.response.alert").
            listener: The Bolt listener.
            legacy_callback_ids: Callback ids already posted in Slack messages
                that this listener also answers; exempt from the prefix and
                removed by the legacy contract task (decisions/transport-slack.md).
            legacy_callback_values: Posted callback ids whose buttons are shared
                between listeners, each with the button values this listener
                answers (e.g. ``{"archive_channel": ("archive",)}``). A click with
                any other value goes on to a listener attached later, such as the
                legacy one. Exempt from the prefix; each (callback id, value) is
                claimed once; removed by the legacy contract task.

        Raises:
            ValueError: An id or value is blank, a value set is empty or a bare
                string, an id is already registered as a block or attachment
                action, a value is already claimed for its callback id, or the
                primary id lacks the plugin's prefix; this aborts boot.
        """
        ...

    def register_view_submission(self, callback_id: str, listener: Callable[..., object]) -> None:
        """Register a native Bolt listener for one modal's view submission.

        The listener takes Bolt's own arguments by name (``ack``, ``body``,
        ``view``, ``client``, ...) and acks first, returning field errors in
        that ack (``ack(response_action="errors", errors=...)``).

        Args:
            callback_id: Exact view ``callback_id``, starting with the plugin's
                entry-point name (e.g. "incident.postmortem.submit").
            listener: The Bolt listener.

        Raises:
            ValueError: The id is blank, lacks the plugin's prefix or is
                already registered; this aborts boot.
        """
        ...

    def register_event(self, event_type: str, listener: Callable[..., object]) -> None:
        """Register a native Bolt listener for every event of one Slack event type.

        The listener takes Bolt's own arguments by name (``ack``, ``body``,
        ``event``, ``client``, ...), acks first, then does its work, and returns
        at once for an event it has no interest in: no matcher is taken. It is
        the only listener that runs for its event type.

        Args:
            event_type: Slack's own event type (e.g. "reaction_added"); it
                carries no plugin prefix.
            listener: The Bolt listener.

        Raises:
            ValueError: The event type is blank or already registered, by this
                plugin or another; this aborts boot.
        """
        ...
