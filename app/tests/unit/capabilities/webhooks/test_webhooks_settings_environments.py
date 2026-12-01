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
def test_an_environment_without_a_run_leaves_the_upgrade_job_off(environment: str) -> None:
    assert _resolved(environment) == (UpgradeMode.OFF, 30, 900, 1000)


def test_production_runs_the_upgrade_job_as_a_dry_run() -> None:
    assert _resolved("production") == (UpgradeMode.DRY_RUN, 30, 900, 1000)
