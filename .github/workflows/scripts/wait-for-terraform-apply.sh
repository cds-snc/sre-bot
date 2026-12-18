#!/bin/bash
# Waits for the Terraform Apply run of the same commit to finish its apply step, so a deploy
# renders from the task definition and IAM policies that commit's terraform produces. A push
# that changes terraform/ and the app starts both workflows at once; without this wait the
# deploy can register a revision whose new secrets the execution role cannot read yet
# (decisions/deployment.md, Serialization). Fails if that apply step did not succeed.
# Succeeds at once when the commit started no Terraform Apply run.
#
# Usage: wait-for-terraform-apply.sh <owner/repository> <commit sha>   (GH_TOKEN must be set)
# Environment: WAIT_POLL_SECONDS, WAIT_TIMEOUT_SECONDS

set -euo pipefail

repository="${1:?usage: wait-for-terraform-apply.sh <owner/repository> <commit sha>}"
sha="${2:?usage: wait-for-terraform-apply.sh <owner/repository> <commit sha>}"
poll="${WAIT_POLL_SECONDS:?WAIT_POLL_SECONDS is required}"
timeout="${WAIT_TIMEOUT_SECONDS:?WAIT_TIMEOUT_SECONDS is required}"
apply_step="Apply Terraform"

run=$(gh api "repos/${repository}/actions/workflows/tf_apply.yml/runs?head_sha=${sha}&event=push" \
  --jq '[.workflow_runs[]] | sort_by(.created_at) | last | .id // empty')
if [[ -z "$run" ]]; then
  echo "No Terraform Apply run for ${sha:0:8}; nothing to wait for."
  exit 0
fi
url="https://github.com/${repository}/actions/runs/${run}"

started=$SECONDS
while true; do
  step=$(gh api "repos/${repository}/actions/runs/${run}/jobs" \
    --jq "[.jobs[].steps[]? | select(.name == \"${apply_step}\")][0] | (.status // \"\") + \" \" + (.conclusion // \"\")")
  read -r status conclusion <<< "$step"
  elapsed=$(( SECONDS - started ))

  if [[ "$status" == "completed" ]]; then
    if [[ "$conclusion" == "success" ]]; then
      echo "Terraform Apply ${url} applied ${sha:0:8} (${elapsed} s waited)."
      exit 0
    fi
    echo "Terraform Apply ${url} ended its apply step ${conclusion}; the deploy stops so it does not run against a partial apply." >&2
    exit 1
  fi

  run_status=$(gh api "repos/${repository}/actions/runs/${run}" --jq '.status + " " + (.conclusion // "")')
  if [[ "$run_status" == completed* ]]; then
    echo "Terraform Apply ${url} ended (${run_status#completed }) without completing its apply step; the deploy stops." >&2
    exit 1
  fi

  if (( elapsed >= timeout )); then
    echo "Terraform Apply ${url} did not finish its apply step within ${timeout} s; the deploy stops." >&2
    exit 1
  fi
  echo "Waiting for Terraform Apply ${url} (${elapsed} s)."
  remaining=$(( timeout - elapsed ))
  sleep $(( poll < remaining ? poll : remaining ))
done
