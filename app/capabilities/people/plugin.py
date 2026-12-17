"""People capability: the app's own record of each human, with the identities and accounts linked to it.

Holds the package's hookimpls, register_requirements first. Registration is
startup-driven and side effect free at import time: only decorated hookimpls
are defined here (decisions/plugins.md).
"""

from capabilities.people.entrypoints.google_import_job import register_google_import_job
from capabilities.people.entrypoints.slack_import_job import register_slack_import_job
from contracts.plugins.namespace import hookimpl
from contracts.plugins.requirements import Requirement
from contracts.scheduler.registry import BackgroundJobRegistry


@hookimpl
def register_requirements() -> list[Requirement]:
    """Declare each vendor or capability capabilities.people cannot run without; none yet."""
    return []


@hookimpl
def register_background_jobs(registry: BackgroundJobRegistry) -> None:
    """Register the Google Directory and Slack account imports unless their [people] mode is off."""
    register_google_import_job(registry)
    register_slack_import_job(registry)
