"""The notify_key_leak plugin: its webhook handler and its catalogue.

The entry point names this module, not the package, because the host configuration phase and
the legacy webhook handler read ``settings.py`` before plugins load (decisions/plugins.md).
Registration is startup-driven: only decorated hookimpls are defined here.
"""

from pathlib import Path

from capabilities.webhooks.api import EventHandler
from contracts.i18n.resources import I18nResourceRegistrar, I18nResourceSpec
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from features.notify_key_leak.entrypoints.webhooks import NotifyKeyLeakHandler


@hookimpl
def register_requirements() -> tuple[Requirement, ...]:
    """Require nothing: without a Notify tenant the handler reports that it could not revoke."""
    return ()


@hookimpl
def register_webhook_handlers() -> tuple[EventHandler, ...]:
    """Contribute the handler the api-key-detected sender kind names."""
    return (NotifyKeyLeakHandler(),)


@hookimpl
def register_i18n_resources(registry: I18nResourceRegistrar) -> None:
    """Register the ``notify_key_leak`` catalogue.

    Args:
        registry: Registrar for translation resource specifications.
    """
    registry.register(
        I18nResourceSpec(
            owner="features.notify_key_leak",
            path=str(Path(__file__).parent / "locales"),
            required=False,
            format="yaml",
            domain="notify_key_leak",
        )
    )
