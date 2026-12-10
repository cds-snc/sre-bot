---
id: TASK-160
title: >-
  Harden the production workflows: per-job permissions, no persisted
  credentials, versioned pins, credential-free image scan
status: Done
assignee: []
created_date: '2026-10-22T15:15:00Z'
updated_date: '2026-12-10T23:51:00Z'
labels:
  - configuration
dependencies:
  - TASK-111.16
references:
  - https://github.com/cds-snc/sre-bot/issues/1781
ordinal: 431000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-111.16 limits manual runs and re-runs of build_and_deploy.yml to repository admins with an in-workflow check (require-admin.sh), which the workflow code enforces. GitHub can enforce it instead: a production environment with required reviewers (up to six users or teams; optionally no self-review) and deployment branches limited to main. Referencing an environment changes the OIDC subject to repo:cds-snc/sre-bot:environment:<name>, so the sre-bot-apply trust policy (not in this repo) must accept it first. Decide whether merge deploys also need approval or only manual runs, then replace or keep the in-workflow check.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 zizmor reports no finding on the production workflows without their TODO(TASK-160) ignores (per-job permissions, persist-credentials false, versioned pins)
- [x] #2 docker_vulnerability_scan.yml is deleted; a weekly scheduled ci_container.yml run scans main's image with no credential and uploads every finding to code scanning from a job that runs no repository code
- [x] #3 decisions/toolchain.md and deployment.md record that sre-bot-apply and sre-bot-plan are organisation-wide AFT roles that keep their main-only trust, and that the production environment (created: main only, no reviewers) is for a repository-owned deploy role in SEC.3; manual runs stay admin-only
- [x] #4 The merge's terraform apply and the next deploy run green with the per-job permissions
- [x] #5 A pull-request run of ci_container.yml has no skipped job, so the failed-run comment reports no failure when every job passed; the weekly scan runs from image_scan_weekly.yml
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-10 (human, as recommended; OQ1 a, OQ2 a). Plan: tmp/sec-1b/plan.md in the Lane A workspace.
1. build_and_deploy.yml: environment production on build, deploy and sbom; top-level permissions {}; per-job permissions (build/deploy id-token write + contents read; sbom id-token write + contents write); persist-credentials false; configure-aws-credentials pinned 7474bc46 # v4.3.1 and dns-proxy-action db1dcfd7 # v1.2.2; require-admin.sh kept.
2. tf_apply.yml: environment production on terragrunt-apply; persist-credentials false.
3. docker_vulnerability_scan.yml deleted (AdministratorAccess to pull from ECR, Trivy 0.65.0 through a third-party chain, never run); ci_container.yml gains a weekly schedule that builds main with no credential and runs the TASK-213 Trivy gate.
4. .github/zizmor.yml: TODO(TASK-160) ignores removed for the production workflows; synced files stay ignored under the synced-files reason (H50).
5. decisions/deployment.md and decisions/toolchain.md: environment, no reviewers and why, scan row, Checks and Changes lines.
6. Plain environment on every job, no deployment: false (the docs state neither the OIDC subject nor the branch rule in that mode).
Rollout: H43 (environment + expanded trust) before the merge; H44 (trust contracted) after one apply and one deploy ran through the environment.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10 (TASK-212): E1 moved here from TASK-212 (not live: sre-bot-apply trusts main only). Scope additions: remove the TODO(TASK-160) ignores in .github/zizmor.yml by fixing them in the same jobs: per-job permissions in build_and_deploy.yml (build and deploy: id-token write, contents read; sbom: id-token write, contents write for the dependency-graph snapshot), persist-credentials false in build_and_deploy, tf_apply, the ECR registry output through env in docker_vulnerability_scan, version comments on the pins. AC #2 as decided: no required reviewers (they would stop every merge deploy); manual runs stay admin-only through require-admin.sh; deployment branches main. The trust change to sre-bot-apply is a change request to the organisation's role repository (H43 expand, H44 contract).

Implemented 2026-12-10: build, deploy and sbom (build_and_deploy.yml) and terragrunt-apply (tf_apply.yml) reference the production environment; top-level permissions {} with per-job permissions; persist-credentials false; dns-proxy-action v1.2.2 and configure-aws-credentials v4.3.1 pins; the sentinel-forward-data-action pin keeps # main with an inline zizmor ignore (no release tags). docker_vulnerability_scan.yml deleted (never run; AdministratorAccess to pull from ECR; Trivy 0.65.0 via security-tools docker-scan v3.2.1 and trivy-action b6643a29, an original pre-compromise commit); ci_container.yml runs weekly on main. zizmor 1.33.1: no findings. Open: AC #1 and #2 are H43 (environment and expanded trust, before the merge); AC #6 is H44 after one apply (this PR's merge runs tf_apply) and one deploy (the next app merge) went through the environment.

2026-12-10 (human): the weekly run also uploads every finding as SARIF to code scanning (category trivy-image). The build job only writes the file and keeps it as an artifact, since it runs pull-request code; a separate security-report job (security-events: write, no checkout, no cloud credential) uploads it on main's scheduled or manual run. Pins past the 7-day cooldown: codeql-action upload-sarif v4.39.5, upload-artifact v7.0.2, download-artifact v8.0.2. Local check: Trivy 0.69.3 SARIF of the pinned base image is valid 2.1.0 with 193 results.

2026-12-10 (human, option a): sre-bot-apply and sre-bot-plan are organisation-wide roles from the AFT global customizations bootstrap, so an environment claim on them is an org template change for every account. The environment references are removed from the workflows; the production environment exists (branch policy main, no reviewers) and is kept for SEC.3's repository-owned deploy role in terraform/oidc_roles.tf (least privilege, trusts only environment:production). No trust change is needed before this merge (H43 step 2 dropped). Former ACs on the environment-scoped trust move to SEC.3.

2026-12-10 (follow-up, human-approved option): #1979's checks were green but the failed-run comment (quipper/comment-failure-action v0.1.1, src/runner.ts:135: any conclusion other than success or neutral) listed the security-report job, which AC #2's design skips on every pull request. The schedule, the manual run on main and the security-report job move to image_scan_weekly.yml, which calls ci_container.yml (workflow_call, report input, the DNS-audit secrets passed by name) with the self-repository syntax $/ (GitHub changelog 2026-07-30: works for reusable workflow calls and resolves at the running commit; zizmor 1.33.1 self-repository audit). The build job still holds no write token; only the caller's security-report job has security-events: write. zizmor 1.33.1 --offline with the repo config: no findings on .github/workflows. dependency-scanning.md updated. The first scheduled run (Monday 10:17 UTC) or a manual run of Weekly image scan on main verifies the SARIF upload.

2026-12-10: AC #4 deploy half: production /version serves a74267f6 (#1978), the first build_and_deploy run after ece88502, green with the per-job permissions; the apply half was H67. AC #5: Build containers CI dispatched on sec/task-160-weekly-scan-workflow (500e0589) ran one job, build, green (human, H74). The first Weekly image scan run on main (Monday 10:17 UTC or a manual run) shows the SARIF upload; it is observation, not an AC.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Production workflows hardened: per-job token permissions, no persisted checkout credentials, actions pinned to versioned releases. docker_vulnerability_scan.yml, which needed the deploy role, is replaced by a credential-free weekly scan of main (image_scan_weekly.yml calling ci_container.yml) that fails on a fixable critical vulnerability and uploads every finding to code scanning from a job that runs no repository code. Pull-request runs of ci_container.yml have a single job, so the failed-run comment reports no false failure. The CI roles are organisation-wide AFT roles; environment-scoped trust moves to SEC.3's repo-owned deploy role.
<!-- SECTION:FINAL_SUMMARY:END -->
