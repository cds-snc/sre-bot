"""Transitory file for Slack platform provider implementation during refactoring.

Slack platform provider implementation.

Provides integration with Slack using the Bolt SDK for Socket Mode.
"""

import logging
import threading
from collections.abc import Callable, Collection, Mapping, Sequence
from functools import cache
from types import MappingProxyType
from typing import Any, cast

import structlog
from slack_bolt import Ack, App, Respond
from slack_bolt.adapter.socket_mode import SocketModeHandler
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from contracts.operations import ErrorCode, OperationResult, OperationStatus
from contracts.services import ServiceScopeOpener
from contracts.slack.models import ArgumentParsingError, CommandPayload, CommandResponse
from infrastructure.i18n import Locale, TranslationKey, Translator
from integrations.slack import LegacySlackBootstrap
from integrations.slack.client import classify_slack_error
from integrations.slack.formatter import SlackBlockKitFormatter
from integrations.slack.help import (
    SLACK_HELP_KEYWORDS,
    SlackHelpGenerator,
)
from integrations.slack.models import CommandDefinition
from integrations.slack.parser import CommandArgumentParser
from integrations.slack.settings import SlackSettings, get_slack_settings

logger = structlog.get_logger()


class SlackWebReply:
    """Send handler replies through a Slack Web client.

    Implements ``contracts.slack.reply.SlackReplySender``. Maps ``SlackApiError``
    to ``OperationResult`` through ``classify_slack_error`` so handlers branch
    on a result instead of catching SDK exceptions
    (decisions/transport-slack.md, Errors).

    The client is resolved on every call: the platform provider only has one
    after it has started, which happens after command registration.
    """

    def __init__(self, client: Callable[[], WebClient | None]) -> None:
        self._client = client

    def post_message(
        self,
        *,
        channel_id: str,
        text: str,
        username: str | None = None,
        icon_url: str | None = None,
    ) -> OperationResult[None]:
        """Post a message to a channel, optionally under a custom name and avatar."""
        return self._call(
            "chat_postMessage",
            lambda client: client.chat_postMessage(channel=channel_id, text=text, username=username, icon_url=icon_url),
        )

    def post_ephemeral(self, *, channel_id: str, user_id: str, text: str) -> OperationResult[None]:
        """Post a message in a channel that only one user sees."""
        return self._call(
            "chat_postEphemeral",
            lambda client: client.chat_postEphemeral(channel=channel_id, user=user_id, text=text),
        )

    def open_view(self, *, trigger_id: str, view: dict[str, Any]) -> OperationResult[str]:
        """Open a modal view and return its id."""
        return self._view_call("views_open", lambda client: client.views_open(trigger_id=trigger_id, view=view))

    def push_view(self, *, trigger_id: str, view: dict[str, Any]) -> OperationResult[str]:
        """Push a modal view onto the interaction's view stack and return its id."""
        return self._view_call("views_push", lambda client: client.views_push(trigger_id=trigger_id, view=view))

    def _view_call(self, method: str, call: Callable[[WebClient], object]) -> OperationResult[str]:
        """Run one view-creating Web API call and return the created view's id."""
        response = self._request(method, call)
        if not response.is_success:
            return _carry_error(response)
        view_id = _view_id(response.data)
        if view_id is None:
            return OperationResult.permanent_error(
                f"Slack {method} returned no view id",
                error_code=ErrorCode.MISSING_VIEW_ID,
            )
        return OperationResult.success(data=view_id)

    def update_view(self, *, view_id: str, view: dict[str, Any], hash: str | None = None) -> OperationResult[None]:  # noqa: A002 -- Slack's parameter name
        """Replace an open modal view."""
        return self._call(
            "views_update",
            lambda client: client.views_update(view=view, view_id=view_id, hash=hash),
        )

    def update_message(
        self,
        *,
        channel_id: str,
        ts: str,
        text: str,
        attachments: Sequence[Mapping[str, Any]] = (),
        blocks: Sequence[Mapping[str, Any]] = (),
    ) -> OperationResult[None]:
        """Replace a message the bot posted."""
        return self._call(
            "chat_update",
            lambda client: client.chat_update(
                channel=channel_id,
                ts=ts,
                text=text,
                attachments=[dict(attachment) for attachment in attachments],
                blocks=[dict(block) for block in blocks],
            ),
        )

    def permalink(self, *, channel_id: str, message_ts: str) -> OperationResult[str]:
        """Return a message's permanent link."""
        response = self._request(
            "chat_getPermalink", lambda client: client.chat_getPermalink(channel=channel_id, message_ts=message_ts)
        )
        if not response.is_success:
            return _carry_error(response)
        link = _field(response.data, "permalink")
        if link is None:
            return OperationResult.permanent_error("Slack chat_getPermalink returned no permalink")
        return OperationResult.success(data=link)

    def user_locale(self, *, user_id: str) -> OperationResult[str]:
        """Return the locale Slack names for a user, as Slack names it."""
        response = self._request("users_info", lambda client: client.users_info(user=user_id, include_locale=True))
        if not response.is_success:
            return _carry_error(response)
        locale = _user_locale(response.data)
        if locale is None:
            return OperationResult.permanent_error("Slack users_info named no locale")
        return OperationResult.success(data=locale)

    def _call(self, method: str, call: Callable[[WebClient], object]) -> OperationResult[None]:
        """Run one Web API call whose response is not needed."""
        result = self._request(method, call)
        if result.is_success:
            return OperationResult.success()
        return _carry_error(result)

    def _request(self, method: str, call: Callable[[WebClient], object]) -> OperationResult[Any]:
        """Run one Web API call and return its response, or turn any failure into an error result."""
        client = self._client()
        if client is None:
            return OperationResult.permanent_error(
                "Slack client is not initialized",
                error_code=ErrorCode.INITIALIZATION_ERROR,
            )

        try:
            response = call(client)
        except SlackApiError as exc:
            return _classified(method, exc)
        except Exception as exc:  # noqa: BLE001 - a reply failure is reported to the handler, never raised
            logger.warning("slack_reply_failed", method=method, error=str(exc))
            return OperationResult(
                status=OperationStatus.PERMANENT_ERROR,
                message=f"Slack {method} failed: {exc}",
                error_code=ErrorCode.UNEXPECTED_ERROR,
                cause=exc,
            )
        return OperationResult.success(data=response)


def _carry_error[T](result: OperationResult[Any]) -> OperationResult[T]:
    """Carry an error result's classification over to another payload type."""
    return OperationResult(
        status=result.status,
        message=result.message,
        error_code=result.error_code,
        retry_after=result.retry_after,
        cause=result.cause,
    )


def _field(response: Any, name: str) -> str | None:
    """Read a non-empty string field of a Slack response, or ``None`` when absent."""
    try:
        value = response[name]
    except KeyError, TypeError:
        return None
    return value if isinstance(value, str) and value else None


def _user_locale(response: Any) -> str | None:
    """Read ``user.locale`` from a Slack ``users.info`` response, or ``None`` when absent."""
    try:
        locale = response["user"]["locale"]
    except KeyError, TypeError:
        return None
    return locale if isinstance(locale, str) and locale else None


def _view_id(response: Any) -> str | None:
    """Read ``view.id`` from a Slack ``views.open`` response, or ``None`` when absent."""
    try:
        view_id = response["view"]["id"]
    except KeyError, TypeError:
        return None
    return view_id if isinstance(view_id, str) and view_id else None


def _classified(method: str, exc: SlackApiError) -> OperationResult[None]:
    """Classify a Slack API error; a code the catalogues do not name is permanent."""
    try:
        status, error_code, retry_after = classify_slack_error(exc)
    except SlackApiError:
        status, error_code, retry_after = OperationStatus.PERMANENT_ERROR, exc.response.get("error"), None

    return OperationResult(
        status=status,
        message=f"Slack {method} failed: {error_code}",
        error_code=error_code,
        retry_after=retry_after,
        cause=exc,
    )


class SlackPlatformProvider:
    """Slack platform provider using Bolt SDK with Socket Mode.

    Provides core functionality for:
    - Sending messages with Block Kit formatting
    - Socket Mode connection management
    - Capability declaration (commands, interactive cards, views)
    - Response formatting using SlackBlockKitFormatter

    Example:
        from integrations.slack.formatter import (
            SlackBlockKitFormatter
        )
        from integrations.slack.settings import get_slack_settings

        settings = get_slack_settings()
        formatter = SlackBlockKitFormatter()
        provider = SlackPlatformProvider(
            settings=settings,
            formatter=formatter,
        )

        # Send message
        result = provider.send_message(
            channel="C123",
            message={"text": "Hello"},
        )
    """

    SLACK_HELP_KEYWORDS = SLACK_HELP_KEYWORDS

    def __init__(
        self,
        settings: SlackSettings,
        formatter: SlackBlockKitFormatter | None = None,
        command_prefix: str = "",
        name: str = "slack",
        enabled: bool = True,
        socket_mode: bool = True,
        version: str = "1.0.0",
        translation_service: Translator | None = None,
    ):
        """Initialize Slack platform provider.

        Args:
            settings: SlackSettings instance with tokens and config
            formatter: Optional SlackBlockKitFormatter for response formatting
            command_prefix: Prefix added to every root slash command ([slack_transport] command_prefix)
            name: Provider name (default: "slack")
            enabled: Run the transport ([slack_transport] enabled); disabled, initialization is skipped
            socket_mode: Receive events over Socket Mode ([slack_transport] socket_mode); false is HTTP Events mode
            version: Provider version (default: "1.0.0")
            translation_service: Optional translation service for i18n support
        """
        self._name = name
        self._version = version
        self._enabled = enabled
        self._socket_mode = socket_mode
        self._logger = logger.bind(provider=name, version=version)
        # Commands stored by full_path (e.g., "sre.dev.aws") as key
        self._commands: dict[str, CommandDefinition] = {}
        # Native Bolt listeners by exact id, attached when the app is initialized.
        # Block and attachment actions share one id namespace; a legacy alias is another key of the same listener.
        self._block_actions: dict[str, Callable[..., object]] = {}
        self._attachment_actions: dict[str, Callable[..., object]] = {}
        self._view_submissions: dict[str, Callable[..., object]] = {}
        self._events: dict[str, Callable[..., object]] = {}
        self._legacy_ids: dict[str, str] = {}
        # A value-scoped alias shares one posted callback id between listeners, one owner per button value;
        # attached after the exact ids with a value matcher, so an unclaimed value reaches a later (legacy) listener.
        self._scoped_attachment_actions: list[tuple[str, frozenset[str], Callable[..., object]]] = []
        self._legacy_callback_values: dict[tuple[str, str], str] = {}
        self._listeners_attached = False
        self._translator: Translator | None = None
        self._scope_opener: ServiceScopeOpener | None = None
        if translation_service:
            self.set_translator(translation_service)

        self._settings = settings
        self._formatter = formatter or SlackBlockKitFormatter()
        self._command_prefix = command_prefix

        # Will be initialized when app is started
        self._app: App | None = None
        self._client: Any | None = None
        # Reads the client on every call: it only exists once the app is initialized.
        self._reply = SlackWebReply(lambda: self._client)

        # Help generator for unified help text generation
        self._help_generator = SlackHelpGenerator(
            commands=self._commands,
            translator=self._translate_or_fallback,
        )

        self._logger.debug(
            "slack_provider_initialized",
            socket_mode=socket_mode,
            enabled=enabled,
        )
        self._handler: SocketModeHandler | None = None  # Socket Mode handler reference
        self._socket_thread: threading.Thread | None = None

    @property
    def name(self) -> str:
        """Get the provider name."""
        return self._name

    @property
    def version(self) -> str:
        """Get the provider version."""
        return self._version

    @property
    def enabled(self) -> bool:
        """Check if the provider is enabled."""
        return self._enabled

    def initialize_app(self) -> OperationResult:
        """Initialize Slack Bolt app with Socket Mode handler.

        Sets up:
        - Bolt App instance
        - Socket Mode handler (if enabled)

        Note: Command handlers are registered separately via register_command()
        or by the application layer (e.g., main.py) directly with the app.

        Returns:
            OperationResult with initialization status
        """
        log = self._logger.bind(socket_mode=self._socket_mode)
        log.debug("initializing_slack_app")

        if not self._enabled:
            log.warning("slack_disabled_skipping_init")
            return OperationResult.permanent_error(
                message="Slack provider is disabled",
                error_code="PROVIDER_DISABLED",
            )

        # Validate required tokens
        if self._socket_mode and not self._settings.app_token:
            log.error("missing_app_token")
            return OperationResult.permanent_error(
                message="APP_TOKEN required for Socket Mode",
                error_code="MISSING_APP_TOKEN",
            )

        if not self._settings.bot_token:
            log.error("missing_bot_token")
            return OperationResult.permanent_error(
                message="BOT_TOKEN is required",
                error_code="MISSING_BOT_TOKEN",
            )

        try:
            # Create Bolt App instance
            self._app = LegacySlackBootstrap().create_app(socket_mode=self._socket_mode)
            self._client = self._app.client
            log.debug("slack_app_created")

            # Auto-register root commands with Slack Bolt
            # Extract unique root commands from registered command tree
            # (e.g., "sre" from "sre.incident", "sre.webhooks", etc.)
            self._auto_register_root_commands()
            self._attach_interaction_listeners()

            # Prepare Socket Mode handler if enabled (start happens separately)
            if self._socket_mode:
                socket_credential = self._settings.app_token
                self._handler = SocketModeHandler(
                    self._app,
                    socket_credential.get_secret_value() if socket_credential else None,
                    logger=logging.getLogger("slack_sdk.socket_mode"),
                )
                log.debug("socket_mode_handler_prepared")
            else:
                log.debug("socket_mode_disabled_http_mode")

            log.info("slack_app_initialized", phase="slack_transport", commands=len(self._commands))
            return OperationResult.success(
                data={"initialized": True, "socket_mode": self._socket_mode},
                message="Slack app initialization completed",
            )

        except Exception as e:
            log.error("slack_app_initialization_failed", error=str(e))
            return OperationResult.permanent_error(
                message=f"Failed to initialize Slack app: {str(e)}",
                error_code="INITIALIZATION_ERROR",
            )

    def get_webhook_router(self):
        """Get webhook router for Slack.

        Slack uses Socket Mode (WebSocket), so no HTTP webhooks are needed.

        Returns:
            None (WebSocket mode, not HTTP)
        """
        return None  # Slack uses Socket Mode (WebSocket), not HTTP webhooks

    def set_translator(self, translator: Translator) -> None:
        """Set translator for i18n support in help generation.

        Args:
            translator: Translator instance for message translation
        """
        self._translator = translator

    def set_scope_opener(self, service_scopes: ServiceScopeOpener) -> None:
        """Set the opener features use to open a per-invocation service scope.

        Args:
            service_scopes: Host-built opener over the service registry.
        """
        self._scope_opener = service_scopes

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        """The service scope opener the host injected.

        Raises:
            RuntimeError: The host has not called ``set_scope_opener``.
        """
        if self._scope_opener is None:
            raise RuntimeError("SlackPlatformProvider has no ServiceScopeOpener; the host must call set_scope_opener first")
        return self._scope_opener

    def _translate_or_fallback(
        self,
        key: str | None,
        fallback: str,
        locale: str = "en-US",
        variables: dict[str, Any] | None = None,
    ) -> str:
        """Translate a key or return fallback if translation unavailable.

        Args:
            key: Translation key (e.g., "commands.geolocate.description")
            fallback: Fallback text if key is None or translation missing
            locale: Locale string (e.g., "en-US", "fr-FR")
            variables: Optional interpolation variables for the message template

        Returns:
            Translated text or fallback
        """
        if not key:
            return fallback

        if not self._translator:
            # No translator configured, use fallback
            self._logger.debug(
                "translation_skipped_no_translator",
                key=key,
                locale=locale,
            )
            return fallback

        try:
            # Create TranslationKey from dot-separated string
            translation_key = TranslationKey.from_string(key)

            # Convert locale string to Locale enum
            locale_enum = Locale.from_string(locale)

            # Attempt translation
            result = self._translator.translate_message(translation_key, locale_enum, variables=variables)

            # Return translation if successful, otherwise fallback
            translated = result if result else fallback
            self._logger.debug(
                "translation_result",
                key=key,
                locale=locale,
                found=bool(result),
                result=translated,
            )
            return translated

        except Exception as e:
            self._logger.warning(
                "translation_failed",
                key=key,
                locale=locale,
                error=str(e),
            )
            return fallback

    def _ensure_parent_chain_exists(self, parent: str) -> None:
        """Ensure all intermediate parent nodes exist in the command tree.

        Auto-generates intermediate command nodes if they don't exist.

        Args:
            parent: Parent command path in dot notation (e.g., "sre.dev" creates "sre" and "sre.dev" nodes)

        Example:
            # Registering command with parent="sre.dev" ensures:
            # 1. "sre" node exists (auto-generated if needed)
            # 2. "sre.dev" node exists (auto-generated if needed)
            # 3. Then registers the actual command as child of "sre.dev"
        """
        if not parent:
            return

        # Split parent chain: "sre.dev" -> ["sre", "dev"]
        parts = parent.split(".")

        # Build intermediate paths: ["sre", "sre.dev"]
        for i in range(len(parts)):
            partial_path = ".".join(parts[: i + 1])

            # Create auto-generated node if doesn't exist
            if partial_path not in self._commands:
                # Determine parent for this node
                node_parent = ".".join(parts[:i]) if i > 0 else None
                node_name = parts[i]
                auto_cmd = CommandDefinition(
                    name=node_name,
                    handler=None,  # No handler for auto-generated nodes
                    description=f"Commands for {node_name}",  # Generic description
                    parent=node_parent,
                    is_auto_generated=True,
                )

                self._commands[partial_path] = auto_cmd

                self._logger.debug(
                    "auto_generated_intermediate_command",
                    path=partial_path,
                    parent=node_parent,
                )

    def _get_child_commands(self, parent_path: str) -> list[CommandDefinition]:
        """Get all direct children of a command node.

        Args:
            parent_path: Parent full_path (e.g., "sre.dev")

        Returns:
            List of child CommandDefinition objects
        """
        children = []
        for cmd in self._commands.values():
            # Check if this command's parent matches
            if cmd.parent == parent_path:
                children.append(cmd)

        return sorted(children, key=lambda c: c.name)

    def get_help_keywords(self) -> frozenset[str]:
        """Get Slack-specific help keywords for text commands."""
        return self.SLACK_HELP_KEYWORDS

    def start(self) -> OperationResult:
        """Start Slack Socket Mode if enabled."""
        log = self._logger.bind(socket_mode=self._socket_mode)

        if not self._socket_mode:
            log.info("socket_mode_start_skipped")
            return OperationResult.success(message="Socket Mode disabled")

        if not self._handler:
            log.error("socket_mode_handler_missing")
            return OperationResult.permanent_error(
                message="Socket Mode handler not initialized",
                error_code="SOCKET_MODE_HANDLER_MISSING",
            )

        try:
            self._socket_thread = threading.Thread(
                target=self._handler.connect,
                daemon=True,
                name="slack-socket-mode",
            )
            self._socket_thread.start()
            log.info("socket_mode_started", phase="slack_transport")
            return OperationResult.success(message="Socket Mode started")
        except Exception as e:
            log.error("socket_mode_start_failed", error=str(e))
            return OperationResult.permanent_error(
                message=f"Failed to start Socket Mode: {str(e)}",
                error_code="SOCKET_MODE_START_FAILED",
            )

    def stop(self) -> None:
        """Stop Slack Socket Mode handler if running."""
        if self._handler:
            self._handler.close()
        if self._socket_thread and self._socket_thread.is_alive():
            self._socket_thread.join(timeout=5)

    def _auto_register_root_commands(self) -> None:
        """Auto-register root commands with Slack Bolt based on registered command tree.

        Analyzes self._commands to extract unique root commands (e.g., "sre" from "sre.incident")
        and registers Slack Bolt handlers for them that delegate to route_hierarchical_command().

        This eliminates the need for manual @bot.command("/sre") registrations in modules/.

        Example:
            After packages register:
            - provider.register_command("incident", parent="sre", ...)
            - provider.register_command("webhooks", parent="sre", ...)

            This method auto-detects "/sre" is needed and registers:
            @bot.command("/sre")
            def handle_sre(ack, command, respond):
                # Calls route_hierarchical_command("sre", ...)
        """
        if not self._app:
            self._logger.warning("app_not_initialized_skipping_root_registration")
            return

        # Extract unique root commands from command tree
        root_commands = set()
        for full_path in self._commands:
            # Extract root from paths like "sre.incident", "sre.webhooks" → "sre"
            root = full_path.split(".")[0]
            root_commands.add(root)

        # Register each root command with Slack Bolt
        for root_command in sorted(root_commands):
            # Build slash command (e.g., /sre, /geolocate)
            slash_command = f"/{self._command_prefix}{root_command}"

            # Create handler closure that captures root_command
            def create_handler(captured_root: str):
                def handler(ack: Ack, command: dict[str, Any], respond: Respond):
                    """Auto-generated root command handler."""
                    ack()

                    # Create base payload from Slack command
                    payload = CommandPayload(
                        text="",  # Will be set by route_hierarchical_command
                        user_id=command.get("user_id", ""),
                        user_email=command.get("user_email"),
                        channel_id=command.get("channel_id"),
                        user_locale=command.get("locale", "en-US"),
                        response_url=command.get("response_url"),
                        platform_metadata=dict(command),
                    )

                    # Route through provider's hierarchical command handler
                    response = self.route_hierarchical_command(
                        root_command=captured_root,
                        text=command.get("text", ""),
                        payload=payload,
                    )

                    # Send response back to Slack
                    self._send_command_response(response, respond)

                return handler

            # Register the handler with Slack Bolt
            self._app.command(slash_command)(create_handler(root_command))

            self._logger.debug(
                "auto_registered_root_command",
                slash_command=slash_command,
                root=root_command,
            )

    def register_block_action(
        self, action_id: str, listener: Callable[..., object], *, legacy_action_ids: Sequence[str] = ()
    ) -> None:
        """Register a native Bolt listener for one block action, by exact ``action_id`` and each legacy alias.

        Raises:
            ValueError: An id is blank or already registered as a block or attachment action.
            RuntimeError: Listeners were already attached to the Bolt app.
        """
        self._register_action("block action", self._block_actions, action_id, listener, legacy_action_ids)

    def register_attachment_action(
        self,
        callback_id: str,
        listener: Callable[..., object],
        *,
        legacy_callback_ids: Sequence[str] = (),
        legacy_callback_values: Mapping[str, Collection[str]] | None = None,
    ) -> None:
        """Register a native Bolt listener for one legacy attachment's ``interactive_message``, by exact ``callback_id``, each legacy alias and each value-scoped alias.

        Raises:
            ValueError: An id or value is blank, a value set is empty or a bare string, an id is already
                registered as a block or attachment action, or a value is already claimed for its callback id.
            RuntimeError: Listeners were already attached to the Bolt app.
        """
        scoped = {
            legacy_id: self._scope_values(legacy_id, values) for legacy_id, values in (legacy_callback_values or {}).items()
        }
        exact = {callback_id, *legacy_callback_ids}
        for legacy_id, values in scoped.items():
            self._require_free(
                "attachment action", self._block_actions.keys() | self._attachment_actions.keys() | exact, legacy_id
            )
            claimed = sorted(value for value in values if (legacy_id, value) in self._legacy_callback_values)
            if claimed:
                raise ValueError(f"Slack attachment action {legacy_id!r} values {claimed} are already claimed")
        self._register_action("attachment action", self._attachment_actions, callback_id, listener, legacy_callback_ids)
        for legacy_id, values in scoped.items():
            self._scoped_attachment_actions.append((legacy_id, values, listener))
            self._legacy_callback_values.update(dict.fromkeys(((legacy_id, value) for value in values), callback_id))
            self._logger.debug(
                "slack_listener_registered", kind="scoped attachment action", listener_id=legacy_id, values=sorted(values)
            )

    @staticmethod
    def _scope_values(legacy_id: str, values: Collection[str]) -> frozenset[str]:
        if isinstance(values, str) or not values or any(not value.strip() for value in values):
            raise ValueError(f"Slack attachment action {legacy_id!r} needs a non-empty collection of non-blank values")
        return frozenset(values)

    def legacy_ids(self) -> Mapping[str, str]:
        """Return each registered legacy id with the new id it aliases, for the legacy contract task to remove."""
        return MappingProxyType(dict(self._legacy_ids))

    def legacy_callback_values(self) -> Mapping[tuple[str, str], str]:
        """Return each value-scoped legacy (callback id, value) with the new id it aliases, for the legacy contract task to remove."""
        return MappingProxyType(dict(self._legacy_callback_values))

    def register_view_submission(self, callback_id: str, listener: Callable[..., object]) -> None:
        """Register a native Bolt listener for one view submission, by exact ``callback_id``.

        Raises:
            ValueError: The id is blank or already registered.
            RuntimeError: Listeners were already attached to the Bolt app.
        """
        self._register_listener("view submission", self._view_submissions, callback_id, listener)

    def register_event(self, event_type: str, listener: Callable[..., object]) -> None:
        """Register a native Bolt listener for every event of one Slack event type.

        Raises:
            ValueError: The event type is blank or already registered.
            RuntimeError: Listeners were already attached to the Bolt app.
        """
        self._register_listener("event", self._events, event_type, listener)

    def _register_action(
        self,
        kind: str,
        listeners: dict[str, Callable[..., object]],
        action_id: str,
        listener: Callable[..., object],
        legacy_ids: Sequence[str],
    ) -> None:
        """Store an action listener under its id and every legacy alias, or none of them when one is taken."""
        ids = (action_id, *legacy_ids)
        taken = (
            self._block_actions.keys()
            | self._attachment_actions.keys()
            | {scoped[0] for scoped in self._scoped_attachment_actions}
        )
        for listener_id in ids:
            self._require_free(kind, taken, listener_id)
            taken.add(listener_id)
        for listener_id in ids:
            self._register_listener(kind, listeners, listener_id, listener)
        self._legacy_ids.update(dict.fromkeys(legacy_ids, action_id))

    def _require_free(self, kind: str, taken: Collection[str], listener_id: str) -> None:
        if self._listeners_attached:
            raise RuntimeError(f"Slack {kind} {listener_id!r} registered after startup")
        if not listener_id.strip():
            raise ValueError(f"Slack {kind} id must not be blank")
        if listener_id in taken:
            raise ValueError(f"Slack {kind} {listener_id!r} is already registered")

    def _register_listener(
        self,
        kind: str,
        listeners: dict[str, Callable[..., object]],
        listener_id: str,
        listener: Callable[..., object],
    ) -> None:
        """Store a listener until the app exists; registration is startup-only and each id is unique."""
        self._require_free(kind, listeners.keys(), listener_id)
        listeners[listener_id] = listener
        self._logger.debug("slack_listener_registered", kind=kind, listener_id=listener_id)

    def _attach_interaction_listeners(self) -> None:
        """Attach the registered action, view-submission and event listeners to the Bolt app, unwrapped."""
        if not self._app:
            return
        for action_id, listener in self._block_actions.items():
            self._app.block_action(action_id)(listener)
        for callback_id, listener in self._attachment_actions.items():
            self._app.attachment_action(callback_id)(listener)
        for callback_id, values, listener in self._scoped_attachment_actions:
            self._app.attachment_action(callback_id, matchers=[_value_in(values)])(listener)
        for callback_id, listener in self._view_submissions.items():
            self._app.view_submission(callback_id)(listener)
        for event_type, listener in self._events.items():
            self._app.event(event_type)(listener)
        self._listeners_attached = True
        self._logger.debug(
            "slack_interaction_listeners_attached",
            block_actions=sorted(self._block_actions),
            attachment_actions=sorted(self._attachment_actions),
            scoped_attachment_actions=sorted(f"{callback_id}:{value}" for callback_id, value in self._legacy_callback_values),
            view_submissions=sorted(self._view_submissions),
            events=sorted(self._events),
        )

    def _tokenize_command_text(self, text: str) -> list[str]:
        """Tokenize Slack command text using quote-aware parsing."""
        parser = CommandArgumentParser([])
        return parser._tokenize(text)

    def route_hierarchical_command(self, root_command: str, text: str, payload: CommandPayload) -> CommandResponse:
        """Route a Slack hierarchical command recursively to leaf command.

        Handles multi-level command hierarchies by recursively routing through
        the command tree. Uses quote-aware tokenization to preserve arguments
        with spaces.

        Flow:
        1. Tokenize text (quote-aware)
        2. Check if first token is help keyword → generate help
        3. Check if first token matches child command → recurse
        4. If no match or no tokens, dispatch to current command

        Args:
            root_command: Current command path (e.g., "sre" or "sre.groups")
            text: Flattened text from Slack (e.g., "groups list --managed")
            payload: CommandPayload with user context

        Returns:
            CommandResponse from handler or auto-generated help

        Example:
            User: /sre groups add email@example.com
            Call: route_hierarchical_command("sre", "groups add email@example.com")
            Internal routing:
              - "sre" + "groups" → "sre.groups" (child found, recurse)
              - "sre.groups" + "add" → "sre.groups.add" (child found, recurse)
              - "sre.groups.add" + "email@..." → no child (dispatch)
            Handler receives: text="email@example.com" (arguments only)
        """
        if not text or not text.strip():
            return self.dispatch_command(root_command, payload)

        tokens = self._tokenize_command_text(text)
        if not tokens:
            return self.dispatch_command(root_command, payload)

        first_word = tokens[0]
        remaining_text = " ".join(tokens[1:]) if len(tokens) > 1 else ""

        # Check for help keyword (early exit, don't recurse deeper)
        if first_word.lower() in self.SLACK_HELP_KEYWORDS:
            payload.text = first_word
            return self.dispatch_command(root_command, payload)

        # Try to recurse to child command
        child_path = f"{root_command}.{first_word}"
        if child_path in self._commands:
            payload.text = remaining_text
            # Recursively route the child to handle arbitrary depth
            return self.route_hierarchical_command(child_path, remaining_text, payload)

        # No child found, dispatch to current command with full text
        payload.text = text
        return self.dispatch_command(root_command, payload)

    def _send_command_response(self, response: CommandResponse, respond: Respond) -> None:
        """Send CommandResponse to Slack using respond function.

        Args:
            response: CommandResponse from handler
            respond: Slack Bolt respond function
        """
        response_type = "ephemeral" if response.ephemeral else "in_channel"

        if response.blocks:
            respond(
                text=response.message or "",
                blocks=response.blocks,
                response_type=response_type,
            )
            return

        if response.attachments:
            respond(
                text=response.message or "",
                attachments=response.attachments,
                response_type=response_type,
            )
            return

        if response.message:
            respond(text=response.message, response_type=response_type)
            return

        respond(text="", response_type=response_type)

    @property
    def formatter(self) -> SlackBlockKitFormatter:
        """Get the Slack Block Kit formatter.

        Returns:
            SlackBlockKitFormatter instance
        """
        return self._formatter

    @property
    def client(self) -> Any:
        """Get the Slack Web API client.

        Available after the provider has been started (``start()``). May be
        ``None`` before initialization.

        Returns:
            The Slack Bolt ``WebClient`` instance, or ``None`` if not started.
        """
        return self._client

    @property
    def reply(self) -> SlackWebReply:
        """Get the reply interface handlers use to post messages and open views.

        Satisfies ``contracts.slack.registrar.SlackCommandRegistrar.reply``.
        Usable only after the provider has been started; before that every
        call returns an error result.
        """
        return self._reply

    @property
    def settings(self) -> SlackSettings:
        """Get Slack platform settings.

        Returns:
            SlackSettings instance
        """
        return self._settings

    @property
    def app(self):
        """Get the Slack Bolt App instance.

        Returns:
            Slack Bolt App instance (or None if not yet initialized)

        Note:
            For legacy support during gradual migration, modules can access
            the managed Bolt app for registering legacy handlers.
        """
        return self._app

    @property
    def socket_mode_handler(self) -> SocketModeHandler | None:
        """Get the Socket Mode handler if initialized."""
        return self._handler

    def get_user_locale(self, user_id: str) -> str:
        """Get user's locale from Slack API.

        Extracts the user's locale preference from their Slack profile.
        Falls back to "en-US" if locale cannot be determined.

        Args:
            user_id: Slack user ID (e.g., "U02KULRUCA2")

        Returns:
            Locale string (e.g., "en-US", "fr-FR")
        """
        default_locale = "en-US"
        supported_locales = ["en-US", "fr-FR"]

        if not user_id:
            return default_locale

        if not self._client:
            self._logger.warning(
                "slack_client_not_available_for_locale_extraction",
                user_id=user_id,
            )
            return default_locale

        try:
            user_info = self._client.users_info(user=user_id, include_locale=True)
            if user_info.get("ok") and user_info.get("user"):
                user_locale = user_info["user"].get("locale")
                if user_locale and isinstance(user_locale, str) and user_locale in supported_locales:
                    self._logger.debug(
                        "user_locale_extracted_from_slack",
                        user_id=user_id,
                        locale=user_locale,
                    )
                    return cast(str, user_locale)
                else:
                    self._logger.debug(
                        "user_locale_not_supported_or_missing",
                        user_id=user_id,
                        locale=user_locale,
                        supported=supported_locales,
                    )
            else:
                self._logger.warning(
                    "slack_users_info_failed",
                    user_id=user_id,
                    ok=user_info.get("ok"),
                )
        except Exception as e:
            self._logger.warning(
                "failed_to_get_user_locale_from_slack",
                user_id=user_id,
                error=str(e),
            )

        return default_locale

    def register_command(
        self,
        command: str,
        handler: Callable[..., CommandResponse] | None,
        description: str = "",
        description_key: str | None = None,
        usage_hint: str = "",
        examples: list | None = None,
        example_keys: list | None = None,
        parent: str | None = None,
        legacy_mode: bool = False,
        arguments: list | None = None,
        schema: type | None = None,
        argument_mapper: Callable | None = None,
        fallback_handler: Callable[[CommandPayload], CommandResponse] | None = None,
    ) -> None:
        """Register a Slack command with hierarchical support and argument parsing.

        Automatically creates intermediate command nodes if parent uses dot notation.
        Supports rich argument parsing with type validation and schema mapping.

        Args:
            command: Command name (e.g., "aws", "test-connection")
            handler: Function that handles CommandPayload → CommandResponse
            description: English description (fallback if translation unavailable)
            description_key: i18n translation key (e.g., "commands.aws.description")
            usage_hint: Usage string (e.g., "<account_id>")
            examples: List of example argument strings
            example_keys: List of translation keys for examples
            parent: Dot notation parent path (e.g., "sre.dev")
            legacy_mode: If True, bypass automatic help interception (for gradual migration)
            arguments: List of Argument definitions for parsing (from integrations.slack.parser)
            schema: Pydantic BaseModel schema for validation
            argument_mapper: Function to transform parsed args Dict to schema fields Dict
            fallback_handler: Optional handler called when command expects arguments but none provided

        Example:
            # Simple command
            provider.register_command(
                command="version",
                handler=handle_version,
                description="Show version",
                parent="sre",
            )

            # With argument parsing
            from integrations.slack.parser import Argument, ArgumentType

            provider.register_command(
                command="list",
                handler=handle_groups_list,
                parent="sre.groups",
                arguments=[
                    Argument(name="--provider", type=ArgumentType.CHOICE, choices=["aws", "google"]),
                    Argument(name="--include-members", type=ArgumentType.BOOLEAN),
                ],
                schema=ListGroupsRequest,
                argument_mapper=lambda parsed: {"provider": parsed.get("--provider")},
            )
        """
        # Auto-generate intermediate nodes if parent specified
        if parent:
            self._ensure_parent_chain_exists(parent)

        # Create the command definition
        cmd_def = CommandDefinition(
            name=command,
            handler=handler,
            description=description,
            description_key=description_key,
            usage_hint=usage_hint,
            examples=examples or [],
            example_keys=example_keys or [],
            parent=parent,
            legacy_mode=legacy_mode,
            arguments=arguments,
            schema=schema,
            argument_mapper=argument_mapper,
            fallback_handler=fallback_handler,
        )

        # Store by full_path
        self._commands[cmd_def.full_path] = cmd_def

        self._logger.debug(
            "slack_command_registered",
            command=command,
            parent=parent,
            full_path=cmd_def.full_path,
            has_description=bool(description or description_key),
        )

    def generate_help(
        self,
        locale: str = "en-US",
        root_command: str | None = None,
    ) -> str:
        """Generate Slack-formatted help text for registered commands.

        Delegates to SlackHelpGenerator for unified help generation.
        Supports hierarchical command display using the dot notation.
        Uses Slack markdown formatting (backticks, asterisks, bullet points).

        Args:
            locale: Locale string (e.g., "en-US", "fr-FR")
            root_command: Optional root command full_path (e.g., "sre.dev")
                         to filter help to only its children. If None, shows
                         all top-level commands.

        Returns:
            Slack-formatted help text with commands and examples

        Example Output:
            ```
            *Available Commands*

            • `/sre` - SRE Operations
            • `/sre dev` - Development tools
              • `/sre dev aws` - AWS development commands
            ```
        """
        if root_command:
            return self._help_generator.generate(root_command, mode="tree", locale=locale)
        return self._help_generator.generate("", mode="tree", locale=locale)

    def generate_command_help(self, command_name: str, locale: str = "en-US") -> str:
        """Generate Slack-formatted help text for a specific command.

        Delegates to SlackHelpGenerator for unified help generation.
        Uses Slack markdown formatting (backticks, asterisks, bullet points).

        Args:
            command_name: Full path of the command (e.g., "sre.dev.aws")
            locale: Locale string (e.g., "en-US", "fr-FR")

        Returns:
            Slack-formatted help text for the specified command
        """
        return self._help_generator.generate(command_name, mode="command", locale=locale)

    def dispatch_command(  # noqa: C901
        self, command_name: str, payload: CommandPayload
    ) -> CommandResponse:
        """Dispatch a command to its registered handler.

        Args:
            command_name: Name of the command to dispatch
            payload: CommandPayload with command text and metadata

        Returns:
            CommandResponse from the handler, or error response if command not found

        Raises:
            None - always returns CommandResponse (no exceptions)
        """
        # Look up command first
        cmd_def = self._commands.get(command_name)
        if not cmd_def:
            return CommandResponse(
                message=f"Unknown command: {command_name}",
                ephemeral=True,
            )

        # Enrich payload with user locale if not already set
        # This ensures platform-specific locale extraction happens automatically
        if not payload.user_locale or payload.user_locale == "en-US":
            # Try to get actual user locale from platform API
            try:
                detected_locale = self.get_user_locale(payload.user_id)
                if detected_locale and detected_locale != "en-US":
                    payload.user_locale = detected_locale
                    self._logger.info(
                        "locale_enriched_from_platform",
                        user_id=payload.user_id,
                        locale=detected_locale,
                    )
            except Exception as e:
                self._logger.warning(
                    "locale_enrichment_failed",
                    user_id=payload.user_id,
                    error=str(e),
                )

        # Get user's locale for help/error messages
        user_locale = payload.user_locale
        self._logger.debug(
            "dispatch_command_locale",
            command=command_name,
            locale=user_locale,
        )

        # If command has no handler (auto-generated parent), show help for children
        # This handles cases like `/sre dev` where `dev` is just a grouping node.
        # Help keyword checking is handled by route_hierarchical_command in
        # platform-specific providers (e.g., SlackPlatformProvider) to avoid
        # duplicate checks and keep dispatch focused on execution.
        if cmd_def.handler is None:
            help_text = self.generate_help(locale=user_locale, root_command=command_name)
            return CommandResponse(message=help_text, ephemeral=True)

        # Dispatch to handler
        try:
            # Parse arguments if defined
            parsed_args = None
            request = None

            if cmd_def.arguments:
                # If command expects arguments but none provided
                if not payload.text or not payload.text.strip():
                    # Use fallback handler if provided, otherwise show help
                    if cmd_def.fallback_handler:
                        return cmd_def.fallback_handler(payload)
                    else:
                        help_text = self.generate_command_help(command_name, locale=user_locale)
                        return CommandResponse(message=help_text, ephemeral=True)

                parser = CommandArgumentParser(cmd_def.arguments)
                try:
                    parsed_args = parser.parse(payload.text)

                    # Apply argument mapper if provided
                    mapped_args = cmd_def.argument_mapper(parsed_args) if cmd_def.argument_mapper else parsed_args

                    # Validate with schema if provided
                    if cmd_def.schema:
                        request = cmd_def.schema(**mapped_args)

                except ArgumentParsingError as e:
                    # Show parsing errors (invalid arguments, unknown options, etc.)
                    return CommandResponse(
                        message=f"❌ Argument parsing error: {e.message}",
                        ephemeral=True,
                    )
                except Exception as e:
                    return CommandResponse(
                        message=f"❌ Validation error: {str(e)}",
                        ephemeral=True,
                    )

            # Call handler with appropriate arguments
            if request is not None:
                # Handler expects: payload, parsed_args, request
                response = cmd_def.handler(payload, parsed_args, request)
            elif parsed_args is not None:
                # Handler expects: payload, parsed_args
                response = cmd_def.handler(payload, parsed_args)
            else:
                # Handler expects: payload only
                response = cmd_def.handler(payload)

            return response
        except Exception as e:
            self._logger.error(
                "command_handler_error",
                command=command_name,
                error=str(e),
            )
            return CommandResponse(
                message=f"Error executing {command_name}: {str(e)}",
                ephemeral=True,
            )

    def __repr__(self) -> str:
        """String representation of the provider."""
        return f"{self.__class__.__name__}(name={self._name!r}, version={self._version!r}, enabled={self._enabled})"


def _value_in(values: frozenset[str]) -> Callable[..., bool]:
    """Bolt listener matcher: the clicked legacy button's value is one of ``values``; no value never matches."""

    def matches(body: dict[str, Any]) -> bool:
        actions = body.get("actions") or [{}]
        return isinstance(actions[0], dict) and actions[0].get("value") in values

    return matches


@cache
def get_slack_provider(*, enabled: bool, socket_mode: bool, command_prefix: str) -> SlackPlatformProvider:
    """Return the process-wide SlackPlatformProvider, built from the transport values the host passes.

    The host reads them from its [slack_transport] slice in the configuration phase
    (server/slack/settings.py); this module never reads that slice.

    Returns:
        The SlackPlatformProvider built with the Slack vendor settings and the transport values.
    """

    return SlackPlatformProvider(
        settings=get_slack_settings(),
        formatter=SlackBlockKitFormatter(),
        command_prefix=command_prefix,
        enabled=enabled,
        socket_mode=socket_mode,
    )
