"""Protocol-conformant fakes for the Slack handler contract."""

from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any

from contracts.operations import OperationResult
from contracts.services import ServiceScopeOpener
from contracts.slack.models import Argument, CommandPayload, CommandResponse
from contracts.slack.reply import SlackReplySender


class FakeSlackReply:
    """Records every reply call and answers each with the same configured result.

    For open_view success, returns a canned view id. For errors, returns the configured error.
    ``user_locale`` answers from ``user_locales`` and fails for a user it does not list.
    """

    def __init__(self, result: OperationResult[Any] | None = None, *, user_locales: Mapping[str, str] | None = None) -> None:
        self.user_locales = dict(user_locales or {})
        if result is None:
            # Default success case: open_view gets a view id, others get None
            self.result = result
        else:
            # Keep the provided result as-is; may be error or success with data
            self.result = result
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def post_message(
        self,
        *,
        channel_id: str,
        text: str,
        username: str | None = None,
        icon_url: str | None = None,
    ) -> OperationResult[None]:
        self.calls.append(("post_message", {"channel_id": channel_id, "text": text, "username": username, "icon_url": icon_url}))
        # For post_message, if we have a configured result, return it as-is for errors, else default success
        if self.result is None:
            return OperationResult.success()
        if self.result.is_success:
            return OperationResult.success()  # Discard the data for this call
        return self.result  # type: ignore[return-value]

    def post_ephemeral(self, *, channel_id: str, user_id: str, text: str) -> OperationResult[None]:
        self.calls.append(("post_ephemeral", {"channel_id": channel_id, "user_id": user_id, "text": text}))
        # Same as post_message
        if self.result is None:
            return OperationResult.success()
        if self.result.is_success:
            return OperationResult.success()
        return self.result  # type: ignore[return-value]

    def open_view(self, *, trigger_id: str, view: dict[str, Any]) -> OperationResult[str]:
        self.calls.append(("open_view", {"trigger_id": trigger_id, "view": view}))
        if self.result is None:
            return OperationResult.success(data="view-id-canned")
        if self.result.is_success:
            # If success but has no data, provide canned id
            return OperationResult.success(data=self.result.data or "view-id-canned")  # type: ignore[arg-type]
        # Return error as-is
        return self.result  # type: ignore[return-value]

    def push_view(self, *, trigger_id: str, view: dict[str, Any]) -> OperationResult[str]:
        self.calls.append(("push_view", {"trigger_id": trigger_id, "view": view}))
        if self.result is None:
            return OperationResult.success(data="view-id-pushed")
        if self.result.is_success:
            return OperationResult.success(data=self.result.data or "view-id-pushed")  # type: ignore[arg-type]
        return self.result  # type: ignore[return-value]

    def update_view(self, *, view_id: str, view: dict[str, Any], hash: str | None = None) -> OperationResult[None]:
        self.calls.append(("update_view", {"view_id": view_id, "view": view, "hash": hash}))
        if self.result is None:
            return OperationResult.success()
        if self.result.is_success:
            return OperationResult.success()
        return self.result  # type: ignore[return-value]

    def update_message(
        self,
        *,
        channel_id: str,
        ts: str,
        text: str,
        attachments: Sequence[Mapping[str, Any]] = (),
        blocks: Sequence[Mapping[str, Any]] = (),
    ) -> OperationResult[None]:
        self.calls.append(
            ("update_message", {"channel_id": channel_id, "ts": ts, "text": text, "attachments": attachments, "blocks": blocks})
        )
        if self.result is None or self.result.is_success:
            return OperationResult.success()
        return self.result  # type: ignore[return-value]

    def permalink(self, *, channel_id: str, message_ts: str) -> OperationResult[str]:
        self.calls.append(("permalink", {"channel_id": channel_id, "message_ts": message_ts}))
        if self.result is None:
            return OperationResult.success(data=f"https://slack.test/archives/{channel_id}/p{message_ts.replace('.', '')}")
        if self.result.is_success:
            return OperationResult.success(data=self.result.data or "https://slack.test/archives/message")  # type: ignore[arg-type]
        return self.result  # type: ignore[return-value]

    def user_locale(self, *, user_id: str) -> OperationResult[str]:
        self.calls.append(("user_locale", {"user_id": user_id}))
        if user_id in self.user_locales:
            return OperationResult.success(data=self.user_locales[user_id])
        return OperationResult.permanent_error("users.info named no locale", error_code="user_not_found")

    def calls_to(self, name: str) -> list[dict[str, Any]]:
        return [kwargs for called, kwargs in self.calls if called == name]


class FakeSlackRegistrar:
    """Records each registered command, action, view submission and event, and exposes a fake reply interface."""

    def __init__(self, reply: FakeSlackReply | None = None, service_scopes: ServiceScopeOpener | None = None) -> None:
        self._reply = reply or FakeSlackReply()
        self._service_scopes = service_scopes
        self.commands: list[dict[str, Any]] = []
        self.block_actions: dict[str, Callable[..., object]] = {}
        self.view_submissions: dict[str, Callable[..., object]] = {}
        self.attachment_actions: dict[str, Callable[..., object]] = {}
        self.events: dict[str, Callable[..., object]] = {}
        self.legacy_ids: dict[str, str] = {}
        self.legacy_callback_values: dict[tuple[str, str], str] = {}

    @property
    def reply(self) -> SlackReplySender:
        return self._reply

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        """The service scope opener the test supplied; raises when none was given, as the provider does."""
        if self._service_scopes is None:
            raise RuntimeError("no ServiceScopeOpener was supplied to this FakeSlackRegistrar")
        return self._service_scopes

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
        self.commands.append(
            {
                "command": command,
                "handler": handler,
                "description": description,
                "description_key": description_key,
                "usage_hint": usage_hint,
                "examples": examples,
                "example_keys": example_keys,
                "parent": parent,
                "legacy_mode": legacy_mode,
                "arguments": arguments,
                "schema": schema,
                "argument_mapper": argument_mapper,
                "fallback_handler": fallback_handler,
            }
        )

    def register_block_action(
        self, action_id: str, listener: Callable[..., object], *, legacy_action_ids: Sequence[str] = ()
    ) -> None:
        self.block_actions[action_id] = listener
        self.legacy_ids.update(dict.fromkeys(legacy_action_ids, action_id))

    def register_attachment_action(
        self,
        callback_id: str,
        listener: Callable[..., object],
        *,
        legacy_callback_ids: Sequence[str] = (),
        legacy_callback_values: Mapping[str, Collection[str]] | None = None,
    ) -> None:
        self.attachment_actions[callback_id] = listener
        self.legacy_ids.update(dict.fromkeys(legacy_callback_ids, callback_id))
        for legacy_id, values in (legacy_callback_values or {}).items():
            self.legacy_callback_values.update(dict.fromkeys(((legacy_id, value) for value in values), callback_id))

    def register_view_submission(self, callback_id: str, listener: Callable[..., object]) -> None:
        self.view_submissions[callback_id] = listener

    def register_event(self, event_type: str, listener: Callable[..., object]) -> None:
        self.events[event_type] = listener

    def command(self, name: str, parent: str | None = None) -> dict[str, Any]:
        """Return the one registration matching ``name`` and ``parent``."""
        (match,) = [entry for entry in self.commands if entry["command"] == name and entry["parent"] == parent]
        return match
