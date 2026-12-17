"""The environment-name audit's CI mode reads SSM parameter names only and never a value.

bin/env-checks.zsh runs for real under zsh with ``--ci``, as the scheduled workflow runs it,
with stub ``aws``, ``gh`` and ``uv`` first on PATH. The ``aws`` stub lists two parameter names
and answers any value read with a canary; ``gh`` records that it was called; ``uv`` runs the
two classifiers with this interpreter. The listed names are one terraform/ssm.tf creates and one
it does not, so the coverage report must judge a terraform name the stub leaves out as missing and
a listed one as supplied. The audit must read no value, call no GitHub listing, and print the
canary nowhere: not in the output, the report or the job summary. The script runs once per module.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPT = REPO_ROOT / "bin" / "env-checks.zsh"
CANARY = "canary-51d0e2b7-not-for-output"

STUB_AWS = """#!/bin/bash
echo "aws $*" >> "$STUB_DIR/calls"
case "$*" in
  *"sts get-caller-identity"*) echo '{"Account":"000000000000"}' ;;
  *"ssm describe-parameters"*) printf '/sre-bot/AWS__TENANT__INSTANCE_ID\\t/sre-bot/GHOST__KEY\\n' ;;
  *"ssm get-parameter"*) echo "$CANARY" ;;
  *) echo "unexpected aws call: $*" >&2; exit 2 ;;
esac
"""

STUB_GH = """#!/bin/bash
echo "gh $*" >> "$STUB_DIR/calls"
exit 1
"""

# uv run --quiet python -m <module> ...: run the module with the test's interpreter.
STUB_UV = f"""#!/bin/bash
shift 3
exec {sys.executable} "$@"
"""


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(body)
    path.chmod(0o755)


@pytest.fixture(scope="module")
def ci_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[subprocess.CompletedProcess[str], Path]:
    tmp_path = tmp_path_factory.mktemp("env_checks_ci")
    zsh = shutil.which("zsh")
    assert zsh, "zsh is required: the audit is a zsh script"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir, "aws", STUB_AWS)
    _stub(bin_dir, "gh", STUB_GH)
    _stub(bin_dir, "uv", STUB_UV)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_DIR": str(tmp_path),
        "CANARY": CANARY,
        "GITHUB_ACTIONS": "true",
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        "ENV_CHECKS_OUT_DIR": str(tmp_path / "out"),
    }
    result = subprocess.run(  # noqa: S603 - fixed argv, stubbed PATH
        [zsh, str(SCRIPT), "--ci"], env=env, capture_output=True, text=True, timeout=120, check=False
    )
    return result, tmp_path


def test_the_ci_audit_judges_coverage_from_names_alone(ci_run: tuple[subprocess.CompletedProcess[str], Path]) -> None:
    """A listed name counts as supplied: CI cannot tell a set value from the placeholder, which stays manual."""
    result, _ = ci_run
    rows = [line for line in result.stdout.splitlines() if line.startswith(("check ", "none ", "delete "))]

    assert result.returncode == 0, result.stdout + result.stderr
    assert any(row.startswith("check  AWS__TENANT__INSTANCE_ARN") and "SSM has no parameter yet" in row for row in rows)
    assert not any("AWS__TENANT__INSTANCE_ID" in row for row in rows)


def test_the_ci_audit_reads_no_value_and_no_github_listing(ci_run: tuple[subprocess.CompletedProcess[str], Path]) -> None:
    _, tmp_path = ci_run
    calls = (tmp_path / "calls").read_text()

    assert "ssm get-parameter " not in calls
    assert "gh " not in calls


def test_the_canary_reaches_no_output(ci_run: tuple[subprocess.CompletedProcess[str], Path]) -> None:
    result, tmp_path = ci_run
    written = [path.read_text() for path in (tmp_path / "out").iterdir()]
    summary = (tmp_path / "summary.md").read_text()

    assert CANARY not in result.stdout + result.stderr
    assert all(CANARY not in text for text in written)
    assert CANARY not in summary
    assert "AWS__TENANT__INSTANCE_ARN" in summary
