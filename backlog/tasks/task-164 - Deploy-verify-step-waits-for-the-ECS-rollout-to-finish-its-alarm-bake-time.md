---
id: TASK-164
title: >-
  Deploy verify waits out the alarm bake time; post-deploy and environment
  checks run in CI
status: Done
assignee: []
created_date: '2026-10-23T18:47:00Z'
updated_date: '2026-12-17T21:46:00Z'
labels:
  - deployment
  - ci
  - dev-tooling
milestone: m-7
dependencies: []
references:
  - bin/deploy-checks.zsh
  - bin/env-checks.zsh
  - app/bin/audit_env_names.py
  - app/bin/audit_env_coverage.py
  - docs/runbooks/roll-back-a-deployment.md
type: task
ordinal: 436000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
With deployment alarms enabled, ECS keeps a rolling deployment IN_PROGRESS through the alarm bake time after the service is stable. The deploy action's waiter returns at steady state, so 'Verify the deployed revision' sees IN_PROGRESS and fails the job, posting a false failure, although the rollout completes moments later. The verify step polls the service until the PRIMARY deployment leaves IN_PROGRESS, inside the existing 15-minute budget: COMPLETED on the registered revision passes; FAILED, a rollback to another revision or the timeout fails. Workflow and its verify script only; no terraform change.

FOLDED IN FROM TASK-177 (human, 2026-10-29): one PR with a size exception (workflow, verify script, read-only OIDC role, helper scripts and decisions/deployment.md). The OIDC role is IAM in terraform, so this task is under the manual-check rule itself: zsh bin/deploy-checks.zsh pre at merge and post after deploy, by hand, for this one merge.

bin/deploy-checks.zsh and bin/env-checks.zsh (with app/bin/audit_env_names.py and audit_env_coverage.py) are read-only helpers the human runs by hand, and the agent reads their output from tmp/. Since the configuration migration closed (2026-10-29), they are required only for a task that changes terraform, the task definition, IAM or SSM parameters, or adds, renames or removes an environment name or secret, and for the contract step that deletes what a running revision used (configuration.md rename rule). Running them in CI would remove the manual step and make the check part of the deploy record.

Shape to decide:
- **Post-deploy checks:** they could run as a job in build_and_deploy after the deploy step, or as a workflow triggered when that run completes. They need the deploy role's read access (ECS describe, ECR, Logs Insights StartQuery and GetQueryResults), which is read-only and prints names, counts and verdicts, never values. They run after the verify step this task fixes.
- **Pre-merge baseline:** the rollback image tag and the error baseline could be a workflow step before deploy, or the deploy run's own record of the previous tag. docs/runbooks/roll-back-a-deployment.md would read it from there.
- **Environment checks:** they could run on a schedule and when a pull request changes settings, terraform/ssm.tf, .devcontainer or .github.
  - GITHUB_TOKEN cannot list Codespaces user or organization secrets. Those sources need a GitHub App token or stay manual; record which ones a workflow can read.
  - Only the plan runs in CI. Apply stays a human step; a workflow never deletes a secret or variable.
- **Where the scripts live:** move them to .github/workflows/scripts/, or keep them in bin/ and call them from the workflow. bin/ is outside the image, and a developer still runs them locally.
- **Output:** a job summary or an artifact instead of tmp/; a failed verdict fails the job.

Security:
- an OIDC role with read-only permissions scoped to the log group, the service and the repository;
- no secret value in any output (CodeQL's clear-text-logging rule applies to the scripts' identifiers);
- outputs go nowhere outside GitHub.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The verify step passes when the PRIMARY deployment reaches COMPLETED on the registered revision within the budget, after any number of IN_PROGRESS polls
- [x] #2 It fails, naming the state and reason, on FAILED, on a PRIMARY deployment of another revision, or when the budget runs out
- [x] #3 verify-ecs-deployment.sh tests cover IN_PROGRESS then COMPLETED, FAILED, a rolled-back revision and the timeout
- [x] #4 decisions/deployment.md states that a deploy is verified only once ECS reports the rollout complete, bake time included
- [x] #5 A decision recorded in decisions/deployment.md: which checks run in CI and where, their triggers, the IAM and token permissions, where the scripts live, and which sources stay manual and why
- [x] #6 The post-deploy checks run automatically after every production deploy and fail the workflow on a failed verdict, with the output in the run's job summary
- [x] #7 The environment-name audit runs in CI on its trigger and publishes its plan; applying a plan stays a human step
- [x] #8 No CI output contains a secret value, checked by a test over the scripts' output with a canary
- [x] #9 The delivery-session process and docs/runbooks no longer ask the human to run the automated checks by hand
- [x] #10 The bin tests and ruff pass for the moved or changed scripts
- [x] #11 The TASK-163 edge post check (bin/deploy-checks.zsh post edge) runs in CI with the other post-deploy checks, or is recorded as retired
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-17, approved by the human 2026-12-17: decisions D1-D6). Plan v1's split is withdrawn: it reverted the TASK-177 fold-in ruling.

D1 Scope: one PR, ACs #1-#11, size exception (TASK-177 fold-in ruling 2026-10-29, reaffirmed 2026-12-17). It adds an IAM role, so this one merge runs bin/deploy-checks.zsh pre and post by hand.

Cause (run 50123794557, aa4e8ffc): aws-actions/amazon-ecs-deploy-task-definition v2.6.4 waits for services-stable, then fails only on rolloutState FAILED. With deployment alarms on, ECS keeps the PRIMARY deployment IN_PROGRESS through a bake time it computes from the alarms (CPU and memory: 5 x 60 s) after steady state (AWS ECS developer guide, deployment-alarm-failure). The one-shot verify read IN_PROGRESS and failed.

D4 Verify polls (ACs #1-#4):
1. .github/workflows/scripts/verify-ecs-deployment.sh <registered ARN> calls aws ecs describe-services itself (VERIFY_CLUSTER, VERIFY_SERVICE) every VERIFY_POLL_SECONDS (15) until VERIFY_TIMEOUT_SECONDS (600): another revision on PRIMARY -> "Deployment rolled back (circuit breaker or alarm)" (message unchanged); COMPLETED on the registered revision -> pass; FAILED -> fail with state and reason; IN_PROGRESS -> one line with the elapsed time, poll again; deadline -> fail naming the state. No ARN fails at once.
2. build_and_deploy.yml verify step passes the ARN and the four values in its env; the deploy action's 15-minute waiter stays.
3. decisions/deployment.md: a deploy is verified only once ECS reports the PRIMARY rollout COMPLETED on its revision, bake time included, with the verify step's own budget.

D2 Role: sre-bot-checks in terraform/oidc_roles.tf (gh_oidc_role module, claim ref:refs/heads/main), policy: ecs:DescribeServices on the service, ecs:DescribeTaskDefinition (*; no resource-level support), ecr:DescribeImages on the repository, logs:StartQuery on /ecs/sre-bot-app, logs:GetQueryResults (*), ssm:DescribeParameters (*; metadata only, never GetParameter). decisions/toolchain.md role table gains the row.

D3 Where checks run (ACs #5-#7, #9, #11):
- build_and_deploy.yml job post-deploy-checks, needs deploy, on success and not a rehearsal: assumes sre-bot-checks, runs zsh bin/deploy-checks.zsh post edge. In GitHub Actions the script prints names, counts and verdicts only (no log samples: the repository is public), compares /version with the run's commit, skips the run listing, writes the RESULT lines to the job summary and exits 1 on any FAIL. summary moves from a task check (TASK-156 is Done) to the standard post checks; edge stays a task check run by CI (AC #11 kept).
- .github/workflows/env_checks.yml: weekly schedule, workflow_dispatch, and pushes to main touching app/infrastructure settings, app/packages/*/settings.py, app/config, terraform/ssm.tf, .devcontainer or .github: zsh bin/env-checks.zsh --ci reads SSM names only (describe-parameters, state present), skips env files and GitHub listings, publishes the report and plan as an artifact and the counts in the job summary. Applying stays a human step; the workflow never deletes. audit_env_coverage treats present as supplied.
- Manual and why (decisions/deployment.md, AC #5): GitHub Actions, Dependabot and Codespaces secrets and variables, and the SSM placeholder state (a value read): GITHUB_TOKEN has no secrets permission and a GitHub App with org secrets read would be a new standing credential. make env-checks by hand only when a PR adds, renames or removes a secret or variable.
- docs/runbooks/roll-back-a-deployment.md and set-up-google-workspace-access.md, the delivery-session skill: the automated checks are read from the run, not run by hand (AC #9). The pre baseline (rollback tag) is the previous run's summary.

D5 Tests (AC #3, #8, #10): app/tests/integration/bin/ with stub aws, gh and curl on PATH: test_bin_verify_ecs_deployment_poll.py (IN_PROGRESS x3 then COMPLETED, FAILED, rolled back, timeout, no ARN); test_bin_deploy_checks_ci_output.py (a canary in log messages and task definition values never reaches stdout or the summary; FAIL exits 1); test_bin_env_checks_ci_names_only.py (names only, never get-parameter, canary absent). Unit: audit_env_coverage present state. decisions/testing.md: a script at a command-line boundary is tested as an integration test with stub executables on PATH.

D6 Rehearsal: after merge and a green deploy, the human runs the runbook's rollback rehearsal (announced, working hours); TASK-164 stays In Progress until its Rehearsals row is added.

First commit also: TASK-145.8.3 Done.
Blast radius: the deploy workflow (verify step, a new job after it), a new read-only role, a new scheduled workflow. Rollback: git revert; the role is removed by the next apply.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-10-29: TASK-177 folded in (human): one PR with a size exception; ACs #5 to #10 are TASK-177's ACs #1 to #6. Stays doc-11 row Z.

2026-10-29 scope line: TASK-175's production and local configuration check (pytest, configuration semantics and requirement resolution) is separate from this task's CI env-name audit; no overlap.

2026-11-03 (from TASK-28.4's approved plan): bin/deploy-checks.zsh boot detection moves from configured_systems_built (now DEBUG) to core_services_initialized (INFO, one per boot); the CI port keys boot on core_services_initialized.

2026-12-10 (TASK-212): any CI role this task adds follows decisions/toolchain.md CI credentials: one purpose, metadata reads only (ViewOnlyAccess level, no secret values or data), trust main or the production environment, defined in the organisation's role repository and added to the ADR's role table.

2026-12-11: TASK-175's production and local configuration check is no longer a pytest test: it is bin/check_deploy_configuration.py, run by make check-deploy-configuration as its own CI step (decisions/plugins.md, decisions/testing.md). Still separate from this task's env-name audit; no overlap.

2026-12-17 implementation (plan v2, D1-D6 approved; human chose checks after apply for tf_apply):
- AC #1-#3: verify-ecs-deployment.sh polls describe-services (15 s, 600 s budget, step env); app/tests/integration/bin/test_bin_verify_ecs_deployment_poll.py: IN_PROGRESS x3 then COMPLETED, FAILED, rolled back, deadline (zero budget, no real time), no ARN. 5 passed.
- AC #4, #5: decisions/deployment.md (verify paragraph, Post-deploy checks, Checks, Changes); toolchain.md role row sre-bot-checks; testing.md scripts at a CLI boundary; security.md and configuration.md point at the CI runs.
- AC #6: build_and_deploy.yml post-deploy-checks (needs deploy, not a rehearsal; EXPECTED_SHA from the deploy job's git_sha output); tf_apply.yml post-apply-checks (5 min after the apply, DEPLOY_CHECKS_SINCE window: boot and configuration summary only if a rollout started in it, version not compared). FAIL exits 1, verdicts to GITHUB_STEP_SUMMARY, Slack failure post. summary moved from a task check (TASK-156 Done) to the standard post checks.
- AC #7: .github/workflows/env_checks.yml (weekly, dispatch, pushes to main on settings/config/ssm.tf/.devcontainer/.github): env-checks.zsh --ci reads SSM names via describe-parameters (state present), no env file, no GitHub listing; report and plan as an artifact; audit_env_coverage treats present as supplied.
- AC #8: test_bin_deploy_checks_ci_output.py and test_bin_env_checks_ci_names_only.py: canary in log lines, task definition values and parameter values never in output, report or summary; no get-parameter, no gh call.
- AC #9: roll-back-a-deployment.md (Find the image tags, Verify) reads the run summaries; no skill or doc asks for the automated checks by hand (rg .claude, .github, docs, decisions). set-up-google-workspace-access.md keeps post google: a task check CI does not run.
- AC #10: app/tests/unit/bin + integration/bin 563 passed earlier, targeted 26+5 passed; ruff clean; shellcheck v0.7.1 clean; zizmor (repo config) no findings after tf_apply.yml moved to per-job permissions.
- AC #11: edge runs in both CI jobs (kept, not retired).
- Gates: lint-imports 21 kept; settings-key-ownership, package-shape, test-seams, task-references OK; full mypy 28 errors in 8 files (main baseline), none in changed files; terraform validate OK.
- Open: the D6 rollback rehearsal after the deploy (deployment.md Rehearsal); task stays In Progress until its Rehearsals row is added.

2026-12-17 Copilot review on #2043 (four threads, all fixed): the post-deploy checks move into the deploy job as its last steps (hold ecs-deploy, judge this run's revision, gated on the verify step's outcome so a failed Slack or Sentinel step never skips them); the post-apply checks move into the apply job (hold terraform-apply; a deploy rolling out inside the window is judged as a rollout and said so); the verify sleep is capped at the remaining budget (test: 1 s budget with a 60 s poll ends after two polls).

2026-12-17: #2043 merged (b6d1da7a) and deployed green; the deploy job's post-deploy checks and the apply job's post-apply checks passed under sre-bot-checks (runs 50158121771, 50158121866). D6 rehearsal run 50160974291: breaker FAILED 21:25:59, rollback COMPLETED by 21:29:21 on sre-bot-task:282, verify failed with Deployment rolled back, revision deregistered; Rehearsals row added (with TASK-165.2.4's PR). The non-JSON WARN text no longer points at samples CI does not print.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The deploy verify step polls ECS until the rollout leaves IN_PROGRESS (alarm bake time included) within its own 10-minute budget; the post-deploy and post-apply checks run as the last steps of the deploy and terraform apply jobs under the read-only sre-bot-checks role, and the environment-name audit runs weekly on SSM names; GitHub and Codespaces secrets stay a manual audit. Merged in #2043, rollback rehearsed 2026-12-17.
<!-- SECTION:FINAL_SUMMARY:END -->
