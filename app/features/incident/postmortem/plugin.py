"""The incident.postmortem plugin: its requirements, the retro schedule flow's and the report draft's Slack handlers and its catalogue.

The entry point names this module, not the package, because the host configuration
phase reads ``postmortem/settings.py`` before plugins load (decisions/plugins.md).
Registration is startup-driven and side effect free at import time (only decorated
hookimpls are defined here).
"""

from contracts.i18n.resources import I18nResourceRegistrar
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.slack.registrar import SlackCommandRegistrar
from features.incident.postmortem.entrypoints import slack, slack_draft, texts


@hookimpl
def register_requirements() -> tuple[Requirement, ...]:
    """Require the Slack and Google Workspace tenants, the retro calendar, the Canada Holidays API and the report ids.

    The flow answers Slack, books on the configured Google calendar and skips public
    holidays read from the Canada Holidays API. The report draft copies the report
    template into the incident folder, both other packages' [incident_core] keys the
    host resolves against the built slices. AI writing is not required: without it
    the draft answers that it is not set up (decisions/plugins.md).
    """
    return (
        Requirement("slack.tenant"),
        Requirement("google_workspace.tenant"),
        Requirement("incident_postmortem.calendar_id"),
        Requirement("canada_holidays.tenant"),
        Requirement("incident_core.folder_id"),
        Requirement("incident_core.report_template_id"),
    )


@hookimpl
def register_slack_commands(registrar: SlackCommandRegistrar) -> None:
    """Register ``/sre incident schedule``, the schedule view's previews and submission, the stale notice's schedule button, and ``/sre incident draft``.

    Args:
        registrar: Slack command registrar.
    """
    slack.register(registrar, registrar.service_scopes)
    slack_draft.register(registrar)


@hookimpl
def register_i18n_resources(registry: I18nResourceRegistrar) -> None:
    """Register the ``incident_postmortem`` catalogue.

    Args:
        registry: Registrar for translation resource specifications.
    """
    texts.register_catalogue(registry)
