"""Unit tests for what each environment's checked-in files resolve the instance upgrade job's keys to.

The real loader reads the base file and the environment's file; the assertions are on the resolved
slice, not on the file text. Only an environment's run procedure sets a mode other than off.
"""

import pytest

from capabilities.webhooks.settings import UpgradeMode, WebhooksSettings
from contracts.configuration import install_configuration_files
from server.configuration.loader import load_configuration_files

pytestmark = pytest.mark.unit


def _resolved(environment: str) -> tuple[UpgradeMode, int, int, int]:
    install_configuration_files(load_configuration_files(environment))
    settings = WebhooksSettings()
    return (
        settings.upgrade_mode,
        settings.upgrade_interval_minutes,
        settings.upgrade_lease_ttl_seconds,
        settings.upgrade_max_items,
    )


@pytest.mark.parametrize("environment", ["ci", "local"])
def test_development_environments_leave_the_upgrade_job_off(environment: str) -> None:
    assert _resolved(environment) == (UpgradeMode.OFF, 30, 900, 1000)


def test_production_dry_runs_the_upgrade_job_every_five_minutes() -> None:
    """Production rereads the table every 5 minutes so the rerun's report follows a deploy closely."""
    assert _resolved("production") == (UpgradeMode.DRY_RUN, 5, 900, 1000)
