---
id: TASK-212
title: >-
  PR-side CI credentials: no cloud credential in pull-request builds, zizmor,
  CODEOWNERS for CI paths
status: Done
assignee: []
created_date: '2026-12-10T16:09:00Z'
updated_date: '2026-12-10T19:09:00Z'
labels:
  - security
  - ci
dependencies: []
priority: high
ordinal: 587000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Attacks from fuzzing to pipeline poisoning are rising (2026-12-10). The PR container build (ci_container.yml) assumed sre-bot-plan and held contents: write while running pull-request code; pr_notify_slack.yml built JSON from the PR title by hand; no workflow linter ran; no CODEOWNERS existed. The IAM read of 2026-12-10 showed sre-bot-plan trusting every ref of the repo with ReadOnlyAccess (production secrets readable from a branch push) and sre-bot-apply trusting main only with AdministratorAccess. Those roles are defined in the organisation's role repository: their changes are change requests there. This task covers what this repository owns.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The PR container build holds no cloud credential and no write token: ci_container.yml has permissions contents: read and no AWS step, and builds with a placeholder GeoLite archive
- [x] #2 The review notice to Slack is built with jq from env vars, so a PR title cannot reshape the payload
- [x] #3 zizmor, pinned by SHA and version, audits .github/ on pull requests and main, fails on findings, and passes; every ignore in .github/zizmor.yml gives its reason
- [x] #4 CODEOWNERS names the owners of .github/, terraform/, bin/ and the Dockerfile
- [x] #5 decisions/toolchain.md has the CI credentials rule, its role table, checks, tolerances and a Changes line
- [x] #6 The PR container build passes on this branch (human dispatch, since .github/** changes skip its pull_request trigger)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-10 (human, as recommended; role changes go to the organisation's role repository).
1. ci_container.yml: permissions contents: read; drop the AWS credentials and S3 download; an empty GeoLite archive with the layout the Dockerfile unpacks; checkout without persisted credentials (E2, E5).
2. pr_notify_slack.yml: payload by jq -n --arg, curl --data @- (E4).
3. zizmor 1.33.1 through zizmorcore/zizmor-action v0.9.2 (SHA), advanced-security false so findings fail, on .github/** for PRs and main. Fix findings in non-synced, non-production workflows (permissions blocks, persist-credentials false, version comments); ignore with reasons: production workflows TODO(TASK-160), synced files (labels, backstage-catalog-helper, export_github_data: fixed in the site-reliability-engineering sync), log_workflow_error's workflow_run (no checkout, no artifact).
4. .github/CODEOWNERS for .github/, terraform/, bin/, Dockerfile (@cds-snc/internal-sre, from catalog-info.yaml).
5. decisions/toolchain.md CI credentials rule with the role table, checks, tolerances, Changes line.
6. Scope changes: TASK-160 (zizmor ignores, per-job permissions, AC2 reworded), TASK-164 (its CI role follows the rule), TASK-202 (row SEC.1c), TASK-203 (CI entries exist).
Out of scope, as change requests: sre-bot-plan trust and permissions, sre-bot-apply split (role repository); synced workflow findings including the labels pin to a commit outside cds-snc/labels main history (site-reliability-engineering).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10: implemented. zizmor 1.33.1 online: 18 findings on main; after: no findings (21 ignored with reasons, 135 suppressed). jq payload checked with a title holding quotes, a backslash and braces: one text key. Placeholder archive checked against the Dockerfile's tar and cp. Online audit found labels.yml pinned to cds-snc/labels ce105ff4 (a GitHub-signed merge of a PR #19 absent from that repo's main history; diff: label colours, node24, vendored @actions/core): a synced file, reported to site-reliability-engineering as a change request. Gates: ruff clean, mypy 28 errors in 8 files (baseline, none touched), pytest 9903 passed. Open: AC #6, the human dispatches ci_container.yml on the branch (its pull_request trigger ignores .github/**); the task closes once that run passes.

2026-12-10: AC #6 verified: ci_container.yml workflow_dispatch on sec/task-210-ci-credentials at 91b0f3c1, success. Review: Copilot threads on log_workflow_error permissions and the zizmor config fixed in 91b0f3c1 and resolved; the DNS audit key thread answered (accepted secret, recorded in toolchain.md) and left for the maintainers.

2026-12-10: renumbered from TASK-210 after merge: Lane B's INF-039 task (#1972) merged with the same id first. Its commits and #1971 still say TASK-210.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Pull-request jobs hold no cloud role and no write token: the PR container build uses a placeholder GeoLite archive instead of assuming sre-bot-plan. The Slack review notice is built with jq. zizmor 1.33.1 (pinned) audits .github/ and fails on findings, with reasoned ignores for the production workflows (TODO(TASK-160)) and the synced files (change request to site-reliability-engineering). CODEOWNERS gives .github/, terraform/, bin/ and the Dockerfile to @cds-snc/internal-sre. decisions/toolchain.md records the CI credentials rule and role table. Role trust and permission changes are change requests to the organisation's role repository.
<!-- SECTION:FINAL_SUMMARY:END -->
