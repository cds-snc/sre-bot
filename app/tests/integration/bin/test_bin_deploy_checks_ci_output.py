"""The post-deploy checks print names, counts and verdicts only when they run in GitHub Actions.

bin/deploy-checks.zsh runs for real under zsh with stub ``aws`` and ``curl`` first on PATH and
``GITHUB_ACTIONS=true``, as the deploy workflow runs it. The stubs put a canary string where a
secret could surface: every log line a Logs Insights query returns, the task definition's
environment values and secret references. The canary must reach neither the step output nor
the job summary, since the repository's run logs are public. The stub's Logs Insights answers
give one count for every count query, which sets whether the error checks pass or fail; the
exit status and the job summary's verdict rows are asserted. After a terraform apply the
workflow sets a window start later than the stub's rollout and no expected commit.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPT = REPO_ROOT / "bin" / "deploy-checks.zsh"
CANARY = "canary-7f3a9c41-not-for-output"
SHA = "0123456789abcdef0123456789abcdef01234567"

# describe-services, describe-task-definition, describe-images and Logs Insights. A query's string is
# kept by start-query so get-query-results answers it: no rows for the Socket Mode error query,
# otherwise one row carrying the canary and the scripted count.
STUB_AWS = """#!/bin/bash
args="$*"
case "$args" in
  *"ecs describe-services"*)
    printf '{"services":[{"deployments":[{"status":"PRIMARY","taskDefinition":"arn:aws:ecs:ca-central-1:0:task-definition/sre-bot-task:9","rolloutState":"COMPLETED","runningCount":1,"desiredCount":1,"createdAt":1700000000}]}]}'
    ;;
  *"ecs describe-task-definition"*"--query"*)
    echo "000000000000.dkr.ecr.ca-central-1.amazonaws.com/sre-bot@sha256:abc"
    ;;
  *"ecs describe-task-definition"*)
    printf '{"taskDefinition":{"containerDefinitions":[{"secrets":[{"name":"SLACK__TOKEN","valueFrom":"%s"}],"environment":[{"name":"ENVIRONMENT","value":"%s"}]}]}}' "$CANARY" "$CANARY"
    ;;
  *"ecr describe-images"*)
    echo "sre-bot-tag"
    ;;
  *"logs start-query"*)
    previous=""
    for argument in "$@"; do
      [[ "$previous" == "--query-string" ]] && printf '%s' "$argument" > "$STUB_DIR/query"
      previous="$argument"
    done
    echo "query-1"
    ;;
  *"logs get-query-results"*"--query status"*)
    echo "Complete"
    ;;
  *"logs get-query-results"*)
    if grep -q "on_error invoked\\|session has been established" "$STUB_DIR/query"; then
      echo '{"results":[]}'
    else
      printf '{"results":[[{"field":"@logStream","value":"ecs/sre-bot/1"},{"field":"@message","value":"boot %s"},{"field":"n","value":"%s"},{"field":"t","value":"1700000060000"}]]}' "$CANARY" "$STUB_COUNT"
    fi
    ;;
  *)
    echo "unexpected aws call: $args" >&2
    exit 2
    ;;
esac
"""

# The deployed version, else the status and content type the -w format asks for.
STUB_CURL = """#!/bin/bash
format=""
previous=""
for argument in "$@"; do
  [[ "$previous" == "-w" ]] && format="$argument"
  previous="$argument"
  url="$argument"
done
if [[ -z "$format" ]]; then
  [[ "$url" == */version ]] && printf '{"version":"%s"}' "$DEPLOYED_SHA"
elif [[ "$format" == '%{http_code}' ]]; then
  printf '200'
else
  printf '200 application/json'
fi
"""


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(body)
    path.chmod(0o755)


def _run(
    tmp_path: Path, count: str, deployed_sha: str = SHA, extra: dict[str, str] | None = None
) -> tuple[subprocess.CompletedProcess[str], str]:
    zsh = shutil.which("zsh")
    assert zsh, "zsh is required: the checks are a zsh script"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir, "aws", STUB_AWS)
    _stub(bin_dir, "curl", STUB_CURL)
    summary = tmp_path / "summary.md"
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "STUB_DIR": str(tmp_path),
        "STUB_COUNT": count,
        "CANARY": CANARY,
        "DEPLOYED_SHA": deployed_sha,
        "GITHUB_ACTIONS": "true",
        "GITHUB_STEP_SUMMARY": str(summary),
        "EXPECTED_SHA": SHA,
        "DEPLOY_CHECKS_OUT_DIR": str(tmp_path / "out"),
        **(extra or {}),
    }
    env = {name: value for name, value in env.items() if value}
    result = subprocess.run(  # noqa: S603 - fixed argv, stubbed PATH
        [zsh, str(SCRIPT), "post"], env=env, capture_output=True, text=True, timeout=120, check=False
    )
    return result, summary.read_text() if summary.exists() else ""


def test_healthy_deploy_passes_and_lists_its_verdicts_in_the_summary(tmp_path: Path) -> None:
    result, summary = _run(tmp_path, count="0")

    assert result.returncode == 0, result.stdout + result.stderr
    for check in ("rollout", "boot_errors", "runtime_errors", "slack_up", "summary_present", "version"):
        assert f"| {check} | PASS" in summary


def test_no_secret_value_or_log_line_reaches_the_output_or_the_summary(tmp_path: Path) -> None:
    """Error counts above zero make the checks print what they print on a bad deploy, samples included."""
    result, summary = _run(tmp_path, count="2")

    assert CANARY not in result.stdout
    assert CANARY not in result.stderr
    assert CANARY not in summary
    assert "SLACK__TOKEN" in result.stdout


def test_a_failed_verdict_fails_the_run(tmp_path: Path) -> None:
    result, summary = _run(tmp_path, count="2")

    assert result.returncode == 1
    assert "| boot_errors | FAIL (2 lines)" in summary


def test_another_deployed_version_fails_the_version_check(tmp_path: Path) -> None:
    result, summary = _run(tmp_path, count="0", deployed_sha="f" * 40)

    assert result.returncode == 1
    assert "| version | FAIL" in summary


def test_after_an_apply_the_window_skips_the_boot_checks_and_the_version(tmp_path: Path) -> None:
    """No rollout started after the apply: boot and configuration summary have nothing to judge."""
    result, summary = _run(tmp_path, count="0", extra={"DEPLOY_CHECKS_SINCE": "1700000500", "EXPECTED_SHA": ""})

    assert result.returncode == 0, result.stdout + result.stderr
    assert "| runtime_errors | PASS" in summary
    assert "| slack_up | PASS" in summary
    assert "boot_errors" not in summary
    assert "summary_present" not in summary
    assert "| version |" not in summary
