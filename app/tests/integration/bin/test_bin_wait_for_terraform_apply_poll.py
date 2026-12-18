"""The deploy workflow's wait script holds a deploy until the same commit's terraform apply step ends.

The script runs for real under bash, as the workflow runs it, with a stub ``gh`` first on
PATH. The stub sorts each ``gh api`` call by endpoint (the push's changed files, the commit's
Terraform Apply runs, the run's jobs, the run itself), answers it with the next document of
that endpoint's scripted sequence, repeating the last, and applies the call's ``--jq`` filter
with the real jq, as gh does. The poll interval is zero, and the deadline cases' budget is
zero. Assertions read the exit status, the message the workflow posts to Slack, and the
endpoints called.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPT = REPO_ROOT / ".github" / "workflows" / "scripts" / "wait-for-terraform-apply.sh"

REPOSITORY = "example-org/sre-bot"
SHA = "5d2825c41d92d2abed5e10e6c83a53249b5d39d9"
BEFORE = "48284d5d00000000000000000000000000000000"
RUN_ID = 50361039398

# Serves $STUB_DIR/<kind>/<n>.json for the n-th call of that kind, then the last one again.
STUB_GH = """#!/bin/bash
path=""
filter="."
while (( $# )); do
  [[ "$1" == "--jq" ]] && filter="$2"
  [[ "$1" == repos/* ]] && path="$1"
  shift
done
case "$path" in
  */compare/*|*/commits/*) kind=files ;;
  */workflows/tf_apply.yml/runs*) kind=runs ;;
  */jobs) kind=jobs ;;
  *) kind=run ;;
esac
echo "$path" >> "$STUB_DIR/calls"
dir="$STUB_DIR/$kind"
count=$(( $(cat "$dir/count" 2>/dev/null || echo 0) + 1 ))
echo "$count" > "$dir/count"
last=$(ls "$dir"/*.json | wc -l)
(( count > last )) && count=$last
jq -r "$filter" "$dir/$count.json"
"""


def _runs(*run_ids: int) -> dict[str, object]:
    return {
        "workflow_runs": [{"id": run_id, "created_at": f"2026-12-18T18:29:{48 + index}Z"} for index, run_id in enumerate(run_ids)]
    }


def _files(*names: str) -> dict[str, object]:
    return {"files": [{"filename": name} for name in names]}


TERRAFORM_AND_APP = _files("app/server/services.py", "terraform/ecs.tf")


def _jobs(status: str | None, conclusion: str | None = None) -> dict[str, object]:
    """The apply job; ``status`` None is a job still queued behind another apply, with no steps yet."""
    steps = (
        []
        if status is None
        else [
            {"name": "Record the apply start", "status": "completed", "conclusion": "success"},
            {"name": "Apply Terraform", "status": status, "conclusion": conclusion},
        ]
    )
    return {"jobs": [{"name": "terragrunt-apply (terraform)", "steps": steps}]}


def _run_state(status: str, conclusion: str | None = None) -> dict[str, object]:
    return {"id": RUN_ID, "status": status, "conclusion": conclusion}


def _wait(
    tmp_path: Path,
    runs: list[dict[str, object]],
    jobs: list[dict[str, object]] | None = None,
    run_states: list[dict[str, object]] | None = None,
    files: dict[str, object] = TERRAFORM_AND_APP,
    before: str = BEFORE,
    timeout: int = 5,
) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "gh"
    stub.write_text(STUB_GH)
    stub.chmod(0o755)
    stub_dir = tmp_path / "responses"
    sequences = {
        "files": [files],
        "runs": runs,
        "jobs": jobs or [_jobs(None)],
        "run": run_states or [_run_state("in_progress")],
    }
    for kind, documents in sequences.items():
        (stub_dir / kind).mkdir(parents=True)
        for number, document in enumerate(documents, start=1):
            (stub_dir / kind / f"{number}.json").write_text(json.dumps(document))
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_DIR": str(stub_dir),
        "WAIT_POLL_SECONDS": "0",
        "WAIT_TIMEOUT_SECONDS": str(timeout),
    }
    bash = shutil.which("bash")
    assert bash, "bash is required: the workflow runs the script with it"
    return subprocess.run(  # noqa: S603 - fixed argv, stubbed PATH
        [bash, str(SCRIPT), REPOSITORY, SHA, before], env=env, capture_output=True, text=True, timeout=30, check=False
    )


def _calls(tmp_path: Path) -> list[str]:
    return (tmp_path / "responses" / "calls").read_text().splitlines()


def test_a_push_without_terraform_changes_or_apply_run_passes_at_once(tmp_path: Path) -> None:
    """The push's files match no tf_apply.yml path: one compare, one run query, then done."""
    result = _wait(tmp_path, [_runs()], files=_files("app/server/services.py"))

    assert result.returncode == 0, result.stderr
    assert "nothing to wait for" in result.stdout
    calls = _calls(tmp_path)
    assert calls[0] == f"repos/{REPOSITORY}/compare/{BEFORE}...{SHA}"
    assert len(calls) == 2
    assert f"head_sha={SHA}" in calls[1]
    assert "event=push" in calls[1]


def test_a_terraform_push_waits_for_a_run_listed_late(tmp_path: Path) -> None:
    """GitHub lists the apply run a few polls after the push; the script waits for it, not past it."""
    result = _wait(
        tmp_path,
        [_runs(), _runs(), _runs(RUN_ID)],
        jobs=[_jobs("completed", "success")],
        files=_files("app/server/services.py", ".github/workflows/tf_apply.yml"),
    )

    assert result.returncode == 0, result.stderr
    assert "waiting for its Terraform Apply run to be listed" in result.stdout
    assert "applied 5d2825c4" in result.stdout
    assert sum("/workflows/tf_apply.yml/runs" in call for call in _calls(tmp_path)) == 3


def test_a_terraform_push_whose_run_is_never_listed_stops_the_deploy(tmp_path: Path) -> None:
    result = _wait(tmp_path, [_runs()], timeout=0)

    assert result.returncode == 1
    assert "no Terraform Apply run was listed within 0 s" in result.stderr


def test_without_a_before_sha_the_commit_files_decide(tmp_path: Path) -> None:
    """A first push to a branch reports an all-zero before sha; the commit's own files are read instead."""
    result = _wait(tmp_path, [_runs()], files=_files("README.md"), before="0" * 40)

    assert result.returncode == 0, result.stderr
    assert _calls(tmp_path)[0] == f"repos/{REPOSITORY}/commits/{SHA}"


def test_an_apply_step_in_progress_then_succeeded_passes(tmp_path: Path) -> None:
    """The step is polled until it completes; success lets the deploy render from what terraform registered."""
    result = _wait(
        tmp_path,
        [_runs(RUN_ID)],
        jobs=[_jobs(None), _jobs("in_progress"), _jobs("completed", "success")],
    )

    assert result.returncode == 0, result.stderr
    assert f"actions/runs/{RUN_ID}" in result.stdout
    assert "applied 5d2825c4" in result.stdout
    assert sum(call.endswith("/jobs") for call in _calls(tmp_path)) == 3


def test_the_latest_run_of_the_commit_is_the_one_waited_for(tmp_path: Path) -> None:
    result = _wait(tmp_path, [_runs(RUN_ID - 1, RUN_ID)], jobs=[_jobs("completed", "success")])

    assert result.returncode == 0, result.stderr
    assert any(call.endswith(f"/runs/{RUN_ID}/jobs") for call in _calls(tmp_path))


def test_a_failed_apply_step_stops_the_deploy(tmp_path: Path) -> None:
    result = _wait(tmp_path, [_runs(RUN_ID)], jobs=[_jobs("completed", "failure")])

    assert result.returncode == 1
    assert "ended its apply step failure" in result.stderr
    assert f"actions/runs/{RUN_ID}" in result.stderr


def test_a_run_that_ends_before_its_apply_step_stops_the_deploy(tmp_path: Path) -> None:
    """A run cancelled while its job was still queued never reports the step; the run's end is the signal."""
    result = _wait(tmp_path, [_runs(RUN_ID)], jobs=[_jobs(None)], run_states=[_run_state("completed", "cancelled")])

    assert result.returncode == 1
    assert "ended (cancelled) without completing its apply step" in result.stderr


def test_an_apply_step_still_running_at_the_deadline_stops_the_deploy(tmp_path: Path) -> None:
    result = _wait(tmp_path, [_runs(RUN_ID)], jobs=[_jobs("in_progress")], timeout=0)

    assert result.returncode == 1
    assert "did not finish its apply step within 0 s" in result.stderr
