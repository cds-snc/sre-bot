"""The deploy configuration check, run as CI runs it: a separate process on a configuration directory.

Each test copies the repository's base and ci files to tmp_path, edits the ci file where the case
needs it, writes a terraform file listing the parameters SSM supplies, and runs
``python -m bin.check_deploy_configuration`` in a subprocess, so the configuration phase and the
plugin loading leave no cached slice or installed state behind. The assertions read the exit code
and the problems the check prints.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from server.configuration import CONFIG_DIR

pytestmark = pytest.mark.integration

APP_ROOT = Path(__file__).resolve().parents[3]


def _configuration(tmp_path: Path, ci_extra: str = "", *, ci_replace: tuple[str, str] | None = None) -> Path:
    directory = tmp_path / "config"
    directory.mkdir()
    (directory / "base.toml").write_text((CONFIG_DIR / "base.toml").read_text(encoding="utf-8"), encoding="utf-8")
    ci = (CONFIG_DIR / "ci.toml").read_text(encoding="utf-8")
    if ci_replace is not None:
        assert ci_replace[0] in ci
        ci = ci.replace(*ci_replace)
    (directory / "ci.toml").write_text(ci + ci_extra, encoding="utf-8")
    return directory


def _ssm_tf(tmp_path: Path, *names: str) -> Path:
    path = tmp_path / "ssm.tf"
    quoted = ", ".join(f'"{name}"' for name in names)
    path.write_text(f"locals {{\n  sre_bot_secret_names = toset([{quoted}])\n}}\n", encoding="utf-8")
    return path


def _run(directory: Path, ssm_tf: Path) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        "-m",
        "bin.check_deploy_configuration",
        "--environment",
        "ci",
        "--secret-source",
        "ssm",
        "--config-dir",
        str(directory),
        "--ssm-tf",
        str(ssm_tf),
    ]
    return subprocess.run(  # noqa: S603 - fixed argv, paths under tmp_path
        command, cwd=APP_ROOT, capture_output=True, text=True, timeout=120, check=False
    )


def test_files_whose_enabled_plugins_need_nothing_pass(tmp_path: Path) -> None:
    result = _run(_configuration(tmp_path), _ssm_tf(tmp_path))

    assert result.returncode == 0, result.stderr
    assert "deploy configuration check passed for ci (ssm)" in result.stdout


def test_an_enabled_plugin_whose_requirements_do_not_resolve_fails_naming_each(tmp_path: Path) -> None:
    directory = _configuration(tmp_path, ci_replace=("oncall_sync = false", "oncall_sync = true"))

    result = _run(directory, _ssm_tf(tmp_path))

    assert result.returncode == 1
    assert "oncall_sync requires opsgenie.tenant, which does not resolve" in result.stderr
    assert "oncall_sync requires slack.user_token, an environment-only secret (SLACK__USER_TOKEN) no source supplies" in (
        result.stderr
    )


def test_a_secret_the_parameter_store_supplies_is_not_reported_missing(tmp_path: Path) -> None:
    directory = _configuration(tmp_path, ci_replace=("oncall_sync = false", "oncall_sync = true"))

    result = _run(directory, _ssm_tf(tmp_path, "SLACK__USER_TOKEN"))

    assert result.returncode == 1
    assert "no source supplies" not in result.stderr


def test_an_invalid_key_fails_the_configuration_phase_naming_it(tmp_path: Path) -> None:
    directory = _configuration(tmp_path, '\n[logging]\nlog_levle = "INFO"\n')

    result = _run(directory, _ssm_tf(tmp_path))

    assert result.returncode == 1
    assert "the configuration phase fails" in result.stderr
    assert "log_levle" in result.stderr
