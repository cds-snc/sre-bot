"""People capability: the app's own record of each human, with the identities and accounts linked to it.

Holds the package's hookimpls, register_requirements first. Registration is
startup-driven and side effect free at import time: only decorated hookimpls
are defined here (decisions/plugins.md).
"""

from pathlib import Path

from capabilities.people.entrypoints.google_import_job import register_google_import_job
from capabilities.people.entrypoints.link_notice_job import register_link_notice_job
from capabilities.people.entrypoints.slack_import_job import register_slack_import_job
from contracts.i18n.resources import I18nResourceRegistrar, I18nResourceSpec
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.scheduler.registry import BackgroundJobRegistry


@hookimpl
def register_requirements() -> list[Requirement]:
    """Declare each vendor or capability capabilities.people cannot run without; none yet."""
    return []


@hookimpl
def register_background_jobs(registry: BackgroundJobRegistry) -> None:
    """Register the Google Directory and Slack account imports and the link notice job unless their [people] mode is off."""
    register_google_import_job(registry)
    register_slack_import_job(registry)
    register_link_notice_job(registry)


@hookimpl
def register_i18n_resources(registry: I18nResourceRegistrar) -> None:
    """Register the capability's catalogue: the link notice's text."""
    registry.register(
        I18nResourceSpec(
            owner="capabilities.people",
            path=str(Path(__file__).parent / "locales"),
            required=True,
            format="yaml",
            domain="people",
        )
    )
