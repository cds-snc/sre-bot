"""Tests for the Slack tenant entries in the checked-in configuration files.

The repository's development files are read with the real loader and the Slack
slice is built on them, with every SLACK__ secret blanked or set as a developer
sets it. The raw files are searched for token prefixes, since a secret must never
sit in a checked-in file.
"""

from collections.abc import Iterator

import pytest

from contracts.configuration import install_configuration_files
from integrations.slack.settings import SlackSettings
from server.configuration.loader import CONFIG_DIR, load_configuration_files

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Build the slice from the files and the variables each test sets, never a developer's .env."""
    monkeypatch.setitem(SlackSettings.model_config, "env_file", None)
    for field in ("bot_token", "user_token", "app_token", "signing_secret"):
        monkeypatch.setenv(f"SLACK__{field.upper()}", "")
    yield


def test_configuration_files_local_names_a_workspace(monkeypatch: pytest.MonkeyPatch) -> None:
    """The developer's environment works in one workspace, named by its tenant entry."""
    monkeypatch.setenv("SLACK__BOT_TOKEN", "xoxb-files-test")
    install_configuration_files(load_configuration_files("local"))

    tenant = SlackSettings().tenant

    assert tenant is not None
    assert tenant.team_id


def test_configuration_files_ci_has_no_tenant() -> None:
    """The test run configures no Slack workspace."""
    install_configuration_files(load_configuration_files("ci"))

    assert SlackSettings().tenant is None


@pytest.mark.parametrize("name", ["base.toml", "local.toml", "ci.toml"])
def test_configuration_files_hold_no_slack_token(name: str) -> None:
    """No checked-in file carries a Slack token or the signing secret."""
    text = (CONFIG_DIR / name).read_text(encoding="utf-8")

    for marker in ("xoxb-", "xoxp-", "xapp-", "bot_token", "user_token", "app_token", "signing_secret"):
        assert marker not in text
