"""The deploy workflow's verify script polls ECS until the rollout leaves IN_PROGRESS.

The script runs for real under bash, as the workflow runs it, with a stub ``aws`` first on
PATH. The stub answers each describe-services call with the next document of a scripted
sequence and repeats the last one, so a test sets the states ECS reports poll by poll. The
poll interval is zero, and the timeout case's budget is zero so its first IN_PROGRESS poll is
already past the deadline. Only the sleep-bound case waits, one second, against a poll
interval far longer than the test's own timeout. Assertions read the exit status and the
message the workflow posts to Slack.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPT = REPO_ROOT / ".github" / "workflows" / "scripts" / "verify-ecs-deployment.sh"

REGISTERED = "arn:aws:ecs:ca-central-1:000000000000:task-definition/sre-bot-task:279"
PREVIOUS = "arn:aws:ecs:ca-central-1:000000000000:task-definition/sre-bot-task:278"

# Serves $STUB_DIR/<n>.json for the n-th describe-services call, then the last one again.
STUB_AWS = """#!/bin/bash
count=$(( $(cat "$STUB_DIR/count" 2>/dev/null || echo 0) + 1 ))
echo "$count" > "$STUB_DIR/count"
last=$(ls "$STUB_DIR"/*.json | wc -l)
(( count > last )) && count=$last
cat "$STUB_DIR/$count.json"
"""


def _service(task_definition: str, rollout: str, reason: str = "") -> dict[str, object]:
    return {
        "services": [
            {
                "taskDefinition": task_definition,
                "deployments": [
                    {
                        "status": "PRIMARY",
                        "taskDefinition": task_definition,
                        "rolloutState": rollout,
                        "rolloutStateReason": reason,
                    },
                ],
            }
        ]
    }


def _run(
    tmp_path: Path, documents: list[dict[str, object]], registered: str = REGISTERED, timeout: int = 5, poll: int = 0
) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "aws"
    stub.write_text(STUB_AWS)
    stub.chmod(0o755)
    stub_dir = tmp_path / "responses"
    stub_dir.mkdir()
    for number, document in enumerate(documents, start=1):
        (stub_dir / f"{number}.json").write_text(json.dumps(document))
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_DIR": str(stub_dir),
        "VERIFY_CLUSTER": "sre-bot-cluster",
        "VERIFY_SERVICE": "sre-bot-service",
        "VERIFY_POLL_SECONDS": str(poll),
        "VERIFY_TIMEOUT_SECONDS": str(timeout),
    }
    bash = shutil.which("bash")
    assert bash, "bash is required: the workflow runs the script with it"
    return subprocess.run(  # noqa: S603 - fixed argv, stubbed PATH
        [bash, str(SCRIPT), registered], env=env, capture_output=True, text=True, timeout=30, check=False
    )


def _calls(tmp_path: Path) -> int:
    return int((tmp_path / "responses" / "count").read_text())


def test_in_progress_polls_then_completed_passes(tmp_path: Path) -> None:
    """The bake time keeps the rollout IN_PROGRESS for several polls; COMPLETED on the registered revision passes."""
    in_progress = _service(REGISTERED, "IN_PROGRESS", "ECS deployment ecs-svc/1 in progress.")
    result = _run(tmp_path, [in_progress, in_progress, in_progress, _service(REGISTERED, "COMPLETED")])

    assert result.returncode == 0, result.stderr
    assert "sre-bot-task:279" in result.stdout
    assert "completed" in result.stdout
    assert _calls(tmp_path) == 4


def test_failed_rollout_fails_with_its_state_and_reason(tmp_path: Path) -> None:
    result = _run(tmp_path, [_service(REGISTERED, "FAILED", "ECS deployment circuit breaker: tasks failed to start.")])

    assert result.returncode == 1
    assert "FAILED" in result.stderr
    assert "circuit breaker: tasks failed to start" in result.stderr


def test_another_revision_on_primary_reports_the_rollback(tmp_path: Path) -> None:
    """A rollback puts the previous revision on PRIMARY; the message stays the one the rehearsal checks for."""
    in_progress = _service(REGISTERED, "IN_PROGRESS")
    result = _run(tmp_path, [in_progress, _service(PREVIOUS, "IN_PROGRESS", "alarm rollback")])

    assert result.returncode == 1
    assert "Deployment rolled back (circuit breaker or alarm)" in result.stderr
    assert "sre-bot-task:278" in result.stderr


def test_a_rollout_still_in_progress_at_the_deadline_fails(tmp_path: Path) -> None:
    result = _run(tmp_path, [_service(REGISTERED, "IN_PROGRESS", "ECS deployment ecs-svc/1 in progress.")], timeout=0)

    assert result.returncode == 1
    assert "still IN_PROGRESS" in result.stderr
    assert "ecs-svc/1 in progress" in result.stderr


def test_no_registered_revision_fails_without_polling(tmp_path: Path) -> None:
    result = _run(tmp_path, [_service(REGISTERED, "COMPLETED")], registered="")

    assert result.returncode == 1
    assert "No task definition was registered" in result.stderr
    assert not (tmp_path / "responses" / "count").exists()


def test_the_last_sleep_never_passes_the_deadline(tmp_path: Path) -> None:
    """A one-second budget with a 60-second poll interval ends after about one second, not sixty."""
    in_progress = _service(REGISTERED, "IN_PROGRESS", "ECS deployment ecs-svc/1 in progress.")
    result = _run(tmp_path, [in_progress], timeout=1, poll=60)

    assert result.returncode == 1
    assert "still IN_PROGRESS after 1 s" in result.stderr
    assert _calls(tmp_path) == 2
