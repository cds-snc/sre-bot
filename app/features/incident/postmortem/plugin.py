"""The incident.postmortem plugin: its requirements, the retro schedule flow's Slack handlers and its catalogue.

The entry point names this module, not the package, because the host configuration
phase reads ``postmortem/settings.py`` before plugins load (decisions/plugins.md).
Registration is startup-driven and side effect free at import time (only decorated
hookimpls are defined here).
"""

from contracts.i18n.resources import I18nResourceRegistrar
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.slack.registrar import SlackCommandRegistrar
from features.incident.postmortem.entrypoints import slack, texts


@hookimpl
def register_requirements() -> tuple[Requirement, ...]:
    """Require the Slack and Google Workspace tenants, the retro calendar and the Canada Holidays API.

    The flow answers Slack, books on the configured Google calendar and skips public
    holidays read from the Canada Holidays API.
    """
    return (
        Requirement("slack.tenant"),
        Requirement("google_workspace.tenant"),
        Requirement("incident_postmortem.calendar_id"),
        Requirement("canada_holidays.tenant"),
    )


@hookimpl
def register_slack_commands(registrar: SlackCommandRegistrar) -> None:
    """Register ``/sre incident schedule``, the schedule view's previews and submission, and the stale notice's schedule button.

    Args:
        registrar: Slack command registrar.
    """
    slack.register(registrar, registrar.service_scopes)


@hookimpl
def register_i18n_resources(registry: I18nResourceRegistrar) -> None:
    """Register the ``incident_postmortem`` catalogue.

    Args:
        registry: Registrar for translation resource specifications.
    """
    texts.register_catalogue(registry)
