#!/bin/bash
# Waits for the Terraform Apply run of the same commit to finish its apply step, so a deploy
# renders from the task definition and IAM policies that commit's terraform produces. A push
# that changes terraform/ and the app starts both workflows at once; without this wait the
# deploy can register a revision whose new secrets the execution role cannot read yet
# (decisions/deployment.md, Serialization). Fails if that apply step did not succeed.
# Whether the push starts an apply comes from its changed files against tf_apply.yml's paths,
# not from the run list alone, since a run GitHub has not listed yet must still be waited for.
# Succeeds at once when the push matches no apply path and no apply run is listed.
#
# Usage: wait-for-terraform-apply.sh <owner/repository> <commit sha> [<sha before the push>]
#        (GH_TOKEN must be set; without a usable before sha, the commit's own files are read)
# Environment: WAIT_POLL_SECONDS, WAIT_TIMEOUT_SECONDS

set -euo pipefail

repository="${1:?usage: wait-for-terraform-apply.sh <owner/repository> <commit sha> [<sha before the push>]}"
sha="${2:?usage: wait-for-terraform-apply.sh <owner/repository> <commit sha> [<sha before the push>]}"
before="${3:-}"
poll="${WAIT_POLL_SECONDS:?WAIT_POLL_SECONDS is required}"
timeout="${WAIT_TIMEOUT_SECONDS:?WAIT_TIMEOUT_SECONDS is required}"
apply_step="Apply Terraform"
# The push paths of tf_apply.yml
apply_paths='^(terraform/|\.github/workflows/tf_apply\.yml$)'

if [[ -n "$before" && ! "$before" =~ ^0+$ ]]; then
  files=$(gh api --paginate "repos/${repository}/compare/${before}...${sha}" --jq '.files[].filename')
else
  files=$(gh api --paginate "repos/${repository}/commits/${sha}" --jq '.files[].filename')
fi
expected=false
if grep -Eq "$apply_paths" <<< "$files"; then
  expected=true
fi

started=$SECONDS
run=""
while [[ -z "$run" ]]; do
  run=$(gh api "repos/${repository}/actions/workflows/tf_apply.yml/runs?head_sha=${sha}&event=push" \
    --jq '[.workflow_runs[]] | sort_by(.created_at) | last | .id // empty')
  [[ -n "$run" ]] && break
  elapsed=$(( SECONDS - started ))
  if [[ "$expected" != "true" ]]; then
    echo "The push of ${sha:0:8} changes no terraform path and no Terraform Apply run is listed; nothing to wait for."
    exit 0
  fi
  if (( elapsed >= timeout )); then
    echo "The push of ${sha:0:8} changes terraform, but no Terraform Apply run was listed within ${timeout} s; the deploy stops." >&2
    exit 1
  fi
  echo "The push changes terraform; waiting for its Terraform Apply run to be listed (${elapsed} s)."
  remaining=$(( timeout - elapsed ))
  sleep $(( poll < remaining ? poll : remaining ))
done
url="https://github.com/${repository}/actions/runs/${run}"

# One budget for both waits: listing the run and its apply step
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
