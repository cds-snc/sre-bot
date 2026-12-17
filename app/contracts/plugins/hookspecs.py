"""Hook specifications for feature plugin lifecycle.

Covers the full lifecycle of a feature package:
  - Requirements: the vendors and capabilities the plugin cannot run without
  - Permissions: the permission ids the plugin's entry points check
  - Slack command, block action and view submission registration
  - HTTP route registration
  - Startup settings validation / cache warmup
  - Capability extension-point declaration
"""

from collections.abc import Callable, Sequence
from typing import Any, Protocol

from fastapi import FastAPI
from structlog.stdlib import BoundLogger

from contracts.content import ContentKindRegistrar
from contracts.i18n.resources import I18nResourceRegistrar
from contracts.plugins.extension_points import ExtensionPointRegistrar
from contracts.plugins.namespace import hookspec
from contracts.plugins.requirements import Requirement
from contracts.queue.registry import QueueHandlerRegistry
from contracts.scheduler.registry import BackgroundJobRegistry
from contracts.security.permissions import Permission
from contracts.slack.registrar import SlackCommandRegistrar
from contracts.workplace import ConfiguredSystems


class EventHandlerRegistrar(Protocol):
    """Registration boundary for feature event handlers.

    This protocol defines the exact contract feature packages must interact with.
    """

    def register_handler(self, event_type: str, handler: Callable[[Any], object]) -> None:
        """Register a handler for an event type."""
        ...


class FeatureLifecycleSpecs:
    """Collection of hookspecs covering the full lifecycle of a feature plugin.

    This includes:
        - Requirements, resolved before any registration
        - Permissions, collected by the host after the requirements
        - Startup validation and warmup
        - Slack command, block action and view submission registration (through the registrar Protocol)
        - HTTP route registration
        - Background job registration
        - i18n resource registration
        - Provisioned-content kind registration
        - Extension-point declaration (capabilities only)
        - Event handler registration

    Each hookspec is optional and called at the appropriate point in the
    application lifecycle. Implement the ones relevant to your feature.
    """

    @hookspec
    def register_requirements(self) -> Sequence[Requirement]:
        """Declare each vendor or capability the plugin requires.

        Called once per plugin, at startup, before any registration hook. The host
        resolves the declarations and aborts boot, naming every unmet setting, when
        one is not configured. A dependency the plugin uses optionally is not declared.

        Returns:
            The settings the plugin requires, such as ``Requirement("slack.tenant")``.
        """
        raise NotImplementedError

    @hookspec
    def register_permissions(self) -> Sequence[Permission]:
        """Declare each permission the plugin's entry points check (decisions/authorization.md).

        Called once per plugin, at startup, after the requirements resolve. Each
        id's first segment is the first segment of the plugin's entry-point name;
        a malformed id, one outside that namespace, or a declaration differing from
        another plugin's for the same id aborts boot naming the plugin.

        Returns:
            The permissions, such as ``Permission("webhooks.admin", PermissionLevel.ROLE)``.
        """
        raise NotImplementedError

    @hookspec
    def register_slack_commands(self, registrar: SlackCommandRegistrar) -> None:
        """Register Slack commands, block actions and view submissions through the registrar.

        Called once per plugin, at startup, with a registrar scoped to that
        plugin's entry-point name.

        Args:
            registrar: Registrar to attach command handlers and Bolt listeners
                to; command handlers reply through ``registrar.reply``.
        """

    @hookspec
    def register_routes(self, app: FastAPI) -> None:
        """Register HTTP routes with the FastAPI application.

        Args:
            app: The FastAPI application instance.
        """

    @hookspec
    def register_i18n_resources(self, registry: I18nResourceRegistrar) -> None:
        """Register feature translation resource locations.

        Args:
            registry: Registrar for translation resource specifications.
        """

    @hookspec
    def register_content_kinds(self, registrar: ContentKindRegistrar) -> None:
        """Register the provisioned-content kinds the plugin reads from the content root.

        Called once per enabled plugin during plugin loading, before any other
        registration hook. A disabled plugin is skipped, so its content directory is never read.

        Args:
            registrar: Registrar the plugin declares its kinds through.
        """

    @hookspec
    def register_extension_points(self, registrar: ExtensionPointRegistrar) -> None:
        """Declare the capability's extension point, if it owns one.

        Capabilities only, at most one each. Called once per plugin after plugin
        loading; the host then adds the point's hookspec class and initializes it
        before feature registration (decisions/lifecycle.md phase 4).

        Args:
            registrar: Registrar scoped to the calling plugin.
        """

    @hookspec
    def register_event_handlers(self, dispatcher: EventHandlerRegistrar) -> None:
        """Register feature event handlers with the application dispatcher.

        Args:
            dispatcher: Registrar for event handlers (the application-scoped event dispatcher).
        """

    @hookspec
    def register_background_jobs(self, registry: BackgroundJobRegistry) -> None:
        """Register recurring feature jobs through the scheduler boundary.

        Args:
            registry: Scheduler-agnostic registry adapter used to register jobs.
        """

    @hookspec
    def register_queue_handlers(self, registry: QueueHandlerRegistry) -> None:
        """Register the handler of each queue message type this feature consumes.

        A type has exactly one handler across all plugins; a second registration stops
        startup (decisions/plugin-architecture.md). Collected only when ``[queue] enabled``
        is true.

        Args:
            registry: The host's queue handler registry.
        """

    @hookspec
    def startup_warmup(self, logger: BoundLogger, systems: ConfiguredSystems) -> None:
        """Validate feature settings and pre-warm caches at startup.

        A hookimpl takes only the arguments it names. One that cannot resolve a
        setting raises ``contracts.configuration.SettingError``, which aborts boot
        naming the setting (decisions/plugins.md).

        Args:
            logger: Structured logger for recording initialization events.
            systems: The configured-systems read, the same the host resolves requirements against.
        """
