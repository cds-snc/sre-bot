"""Checked-in values of the host, Slack transport and Notify API-key-leak tables in the development files."""

import tomllib

import pytest

from server.configuration import CONFIG_DIR

pytestmark = pytest.mark.unit


def _table(environment: str, name: str) -> dict:
    with (CONFIG_DIR / f"{environment}.toml").open("rb") as file:
        return tomllib.load(file).get(name, {})


@pytest.mark.parametrize("environment", ["local", "ci"])
def test_development_notify_api_key_leak_posts_to_the_test_channel(environment: str) -> None:
    """Local and ci post to the SRE test channel and mention no group."""
    table = _table(environment, "notify_api_key_leak")

    assert table["channel_id"] == "C033L7RGCT0"
    assert table["oncall_group_id"] == ""


def test_command_prefix_per_environment() -> None:
    """The base file keeps commands unprefixed; local uses dev-."""
    assert _table("base", "slack_transport")["command_prefix"] == ""
    assert _table("local", "slack_transport")["command_prefix"] == "dev-"


@pytest.mark.parametrize("name", ["server", "slack_transport", "notify_api_key_leak"])
def test_base_file_holds_each_table(name: str) -> None:
    """The base file carries every slice's table."""
    assert _table("base", name)
