"""Loading the [queue] slice: the repository's base values, their terraform copies, and the boot bounds.

The tests install configuration files from tmp_path (or the repository's own base.toml) with
the QUEUE variables removed and the .env file disabled, so each observes only what it writes.
Terraform is read as text: the app's copies of the queue's retention, receive count and
visibility must equal the defaults terraform/variables.tf deploys.
"""

import os
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from contracts.configuration import ConfigurationError, install_configuration_files
from infrastructure.queue.settings import QueueSettings, get_queue_settings
from server.configuration.loader import CONFIG_DIR, TomlConfigurationFiles

pytestmark = pytest.mark.unit

_VARIABLES = Path(__file__).resolve().parents[5] / "terraform" / "variables.tf"


@pytest.fixture(autouse=True)
def _queue_env_isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setitem(QueueSettings.model_config, "env_file", None)
    for key in tuple(os.environ):
        if key.upper().startswith("QUEUE_"):
            monkeypatch.delenv(key, raising=False)
    get_queue_settings.cache_clear()
    yield
    get_queue_settings.cache_clear()


def _install(tmp_path: Path, queue_table: str) -> None:
    (tmp_path / "base.toml").write_text(f"[queue]\n{queue_table}", encoding="utf-8")
    (tmp_path / "local.toml").write_text("", encoding="utf-8")
    install_configuration_files(
        TomlConfigurationFiles(environment="local", paths=(tmp_path / "base.toml", tmp_path / "local.toml"))
    )


def _install_repository_base(tmp_path: Path) -> None:
    (tmp_path / "local.toml").write_text("", encoding="utf-8")
    install_configuration_files(
        TomlConfigurationFiles(environment="local", paths=(CONFIG_DIR / "base.toml", tmp_path / "local.toml"))
    )


def _terraform_default(name: str) -> int:
    text = _VARIABLES.read_text(encoding="utf-8")
    match = re.search(rf'^variable "{name}" \{{\n(.*?)^\}}', text, re.DOTALL | re.MULTILINE)
    assert match is not None, f"variables.tf declares no {name}"
    default = re.search(r"default\s*=\s*(\d+)", match.group(1))
    assert default is not None, f"{name} has no numeric default"
    return int(default.group(1))


def test_the_repository_base_keeps_the_queue_off_and_names_the_terraform_resources(tmp_path: Path):
    _install_repository_base(tmp_path)

    settings = get_queue_settings()

    assert settings.enabled is False
    assert settings.queue_name == "sre-bot-work"
    assert settings.dead_letter_queue_name == "sre-bot-work-dlq"
    assert settings.outbox_table_name == "sre_bot_outbox"


@pytest.mark.parametrize(
    ("setting", "variable"),
    [
        ("dead_letter_retention_seconds", "work_queue_dlq_retention_seconds"),
        ("max_receive_count", "work_queue_max_receive_count"),
        ("visibility_timeout_seconds", "work_queue_visibility_timeout_seconds"),
    ],
)
def test_the_app_copy_of_a_queue_value_equals_its_terraform_default(tmp_path: Path, setting: str, variable: str):
    _install_repository_base(tmp_path)

    assert getattr(get_queue_settings(), setting) == _terraform_default(variable)


def test_a_dedup_window_shorter_than_dead_letter_retention_plus_margin_fails_the_load(tmp_path: Path):
    _install(tmp_path, "dead_letter_retention_seconds = 1000\ndedup_margin_seconds = 100\ndedup_ttl_seconds = 1099\n")

    with pytest.raises(ConfigurationError, match="dedup_ttl_seconds"):
        QueueSettings()


def test_a_dedup_window_covering_retention_plus_margin_loads(tmp_path: Path):
    _install(tmp_path, "dead_letter_retention_seconds = 1000\ndedup_margin_seconds = 100\ndedup_ttl_seconds = 1100\n")

    assert QueueSettings().dedup_ttl_seconds == 1100


def test_a_stale_threshold_not_above_the_relay_minimum_age_fails_the_load(tmp_path: Path):
    _install(tmp_path, "relay_min_age_seconds = 60\noutbox_stale_seconds = 60\n")

    with pytest.raises(ConfigurationError, match="outbox_stale_seconds"):
        QueueSettings()


@pytest.mark.parametrize("line", ["wait_time_seconds = 21", "max_in_flight = 0", "max_in_flight = 11"])
def test_a_value_outside_the_queue_bounds_fails_the_load(tmp_path: Path, line: str):
    _install(tmp_path, f"{line}\n")

    with pytest.raises(ConfigurationError):
        QueueSettings()


def test_an_unknown_key_fails_the_load(tmp_path: Path):
    _install(tmp_path, "queue_url = 'https://example'\n")

    with pytest.raises(ConfigurationError, match="queue_url"):
        QueueSettings()
