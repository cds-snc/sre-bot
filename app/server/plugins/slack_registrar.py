"""Slack registrar scoped to one plugin's entry-point name.

The host hands each plugin's ``register_slack_commands`` hookimpl its own
``PluginSlackRegistrar``, so every block-action and view-submission id it
registers carries that plugin's entry-point name and two plugins cannot
claim the same id. A legacy id (an alias already posted in Slack messages) is
exempt from the prefix, must be non-blank and unique, and is logged once at
registration so the legacy contract task can find it; a value-scoped legacy
callback id is logged once per value. Commands, events (whose types are
Slack's own names) and the reply interface pass through unchanged.

See: decisions/transport-slack.md (Block actions and view submissions, Events),
decisions/platform-entrypoints.md rule 2
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any

import structlog

from contracts.services import ServiceScopeOpener
from contracts.slack.models import Argument, CommandPayload, CommandResponse
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.slack.reply import SlackReplySender

logger = structlog.get_logger()


class PluginSlackRegistrar:
    """Delegates to the host registrar, rejecting listener ids outside the plugin's namespace."""

    def __init__(self, registrar: SlackCommandRegistrar, plugin_name: str) -> None:
        self._registrar = registrar
        self.plugin_name = plugin_name

    @property
    def reply(self) -> SlackReplySender:
        """The host registrar's reply interface."""
        return self._registrar.reply

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        """The host registrar's service scope opener."""
        return self._registrar.service_scopes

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
        """Register a command on the host registrar unchanged."""
        self._registrar.register_command(
            command,
            handler,
            description=description,
            description_key=description_key,
            usage_hint=usage_hint,
            examples=examples,
            example_keys=example_keys,
            parent=parent,
            legacy_mode=legacy_mode,
            arguments=arguments,
            schema=schema,
            argument_mapper=argument_mapper,
            fallback_handler=fallback_handler,
        )

    def register_block_action(
        self, action_id: str, listener: Callable[..., object], *, legacy_action_ids: Sequence[str] = ()
    ) -> None:
        """Register a block action whose id starts with the plugin's entry-point name, with its legacy aliases."""
        self._require_own_prefix(action_id)
        self._require_valid_legacy_ids(legacy_action_ids)
        self._registrar.register_block_action(action_id, listener, legacy_action_ids=legacy_action_ids)
        self._log_legacy_ids(action_id, legacy_action_ids)

    def register_attachment_action(
        self,
        callback_id: str,
        listener: Callable[..., object],
        *,
        legacy_callback_ids: Sequence[str] = (),
        legacy_callback_values: Mapping[str, Collection[str]] | None = None,
    ) -> None:
        """Register an attachment action whose id starts with the plugin's entry-point name, with its legacy aliases."""
        scoped = legacy_callback_values or {}
        self._require_own_prefix(callback_id)
        self._require_valid_legacy_ids(legacy_callback_ids)
        self._require_valid_scopes(legacy_callback_ids, scoped)
        self._registrar.register_attachment_action(
            callback_id, listener, legacy_callback_ids=legacy_callback_ids, legacy_callback_values=legacy_callback_values
        )
        self._log_legacy_ids(callback_id, legacy_callback_ids)
        for legacy_id, values in scoped.items():
            for value in values:
                logger.debug(
                    "slack_legacy_id_registered", plugin=self.plugin_name, legacy_id=legacy_id, value=value, id=callback_id
                )

    def register_view_submission(self, callback_id: str, listener: Callable[..., object]) -> None:
        """Register a view submission whose id starts with the plugin's entry-point name."""
        self._require_own_prefix(callback_id)
        self._registrar.register_view_submission(callback_id, listener)

    def register_event(self, event_type: str, listener: Callable[..., object]) -> None:
        """Register an event listener on the host registrar unchanged; the host refuses a second one for its type."""
        self._registrar.register_event(event_type, listener)

    def _require_valid_legacy_ids(self, legacy_ids: Sequence[str]) -> None:
        if any(not legacy_id.strip() for legacy_id in legacy_ids):
            raise ValueError(f"Slack legacy ids of plugin {self.plugin_name!r} must not be blank.")
        repeated = sorted({legacy_id for legacy_id in legacy_ids if legacy_ids.count(legacy_id) > 1})
        if repeated:
            raise ValueError(f"Slack legacy ids {repeated} of plugin {self.plugin_name!r} are repeated.")

    def _require_valid_scopes(self, legacy_ids: Sequence[str], scoped: Mapping[str, Collection[str]]) -> None:
        self._require_valid_legacy_ids(list(scoped))
        for legacy_id, values in scoped.items():
            if legacy_id in legacy_ids:
                raise ValueError(
                    f"Slack legacy id {legacy_id!r} of plugin {self.plugin_name!r} is both unscoped and value-scoped."
                )
            if isinstance(values, str) or not values:
                raise ValueError(
                    f"Slack legacy id {legacy_id!r} of plugin {self.plugin_name!r} needs a non-empty collection of values."
                )
            self._require_valid_legacy_ids(list(values))

    def _log_legacy_ids(self, listener_id: str, legacy_ids: Sequence[str]) -> None:
        for legacy_id in legacy_ids:
            logger.debug("slack_legacy_id_registered", plugin=self.plugin_name, legacy_id=legacy_id, id=listener_id)

    def _require_own_prefix(self, listener_id: str) -> None:
        if not listener_id.startswith(f"{self.plugin_name}."):
            raise ValueError(f"Slack id {listener_id!r} must start with the plugin's entry-point name {self.plugin_name!r}.")
