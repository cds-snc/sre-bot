"""Incident scribe subdomain: AI-drafted incident documents.

Exposes the ``/sre incident draft`` Slack subcommand and the scribe i18n resources via pluggy hookimpls, and requires the
OpenAI, Slack and Google Workspace tenants, the [ai_writing] model and the
[incident_core] report folder and template ids (decisions/plugins.md register_requirements). Registration is
startup-driven and side effect free at import time (only decorated hookimpls
are defined here).
"""

from pathlib import Path

from contracts.i18n.resources import I18nResourceRegistrar, I18nResourceSpec
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.slack.registrar import SlackCommandRegistrar
from features.incident.scribe.entrypoints import slack


@hookimpl
def register_requirements() -> tuple[Requirement, ...]:
    """Require the tenants, the AI writing model and the incident report ids: drafting has no fallback without them.

    The [ai_writing] model and the [incident_core] folder and template ids are other
    packages' keys; the host resolves them against the slices the configuration phase built.
    """
    return (
        Requirement("openai.tenant"),
        Requirement("ai_writing.model"),
        Requirement("slack.tenant"),
        Requirement("google_workspace.tenant"),
        Requirement("incident_core.folder_id"),
        Requirement("incident_core.report_template_id"),
    )


@hookimpl
def register_slack_commands(registrar: SlackCommandRegistrar) -> None:
    """Register the ``draft`` subcommand.

    Args:
        registrar: Slack command registrar.
    """
    slack.register(registrar)


@hookimpl
def register_i18n_resources(registry: I18nResourceRegistrar) -> None:
    """Register the incident scribe translation resource location.

    The ``locales`` directory holds the ``incident_draft`` catalogue.

    Args:
        registry: Registrar for translation resource specifications.
    """
    locales_path = Path(__file__).parent / "locales"
    registry.register(
        I18nResourceSpec(
            owner="features.incident.scribe",
            path=str(locales_path),
            required=False,
            format="yaml",
            domain="incident_scribe",
        )
    )
