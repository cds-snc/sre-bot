"""The session guard refuses any open of the deployment's configuration file and nothing else.

The root conftest installs the audit hook once per session, so these tests exercise the installed
hook: an open of app/config/production.toml, directly or through the real loader, raises the
guard's error naming the rule, while a production.toml the test writes to tmp_path and the
development files still open.
"""

from pathlib import Path

import pytest

from server.configuration import CONFIG_DIR, load_configuration_files
from tests.fixtures.deployment_file_guard import DeploymentConfigurationReadError

pytestmark = pytest.mark.unit


def test_opening_the_deployment_file_fails_naming_the_rule() -> None:
    with pytest.raises(DeploymentConfigurationReadError, match="tests read no deployment's configuration file"):
        (CONFIG_DIR / "production.toml").read_text(encoding="utf-8")


def test_loading_the_deployment_environment_from_the_real_directory_fails() -> None:
    with pytest.raises(DeploymentConfigurationReadError):
        load_configuration_files("production")


def test_a_path_spelled_through_another_directory_is_still_refused() -> None:
    spelled = CONFIG_DIR / ".." / "config" / "production.toml"

    with pytest.raises(DeploymentConfigurationReadError):
        spelled.open("rb")


def test_a_deployment_file_written_by_the_test_loads(tmp_path: Path) -> None:
    (tmp_path / "base.toml").write_text("", encoding="utf-8")
    (tmp_path / "production.toml").write_text("", encoding="utf-8")

    files = load_configuration_files("production", tmp_path)

    assert files.paths == (tmp_path / "base.toml", tmp_path / "production.toml")


@pytest.mark.parametrize("name", ["base.toml", "ci.toml", "local.toml"])
def test_the_development_files_open(name: str) -> None:
    assert (CONFIG_DIR / name).read_text(encoding="utf-8")
