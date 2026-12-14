---
id: TASK-211
title: >-
  Base image security updates: Renovate moves Python patch and digest updates
  without approval; stale base digest bumped
status: Done
assignee: []
created_date: '2026-12-10T18:00:00Z'
updated_date: '2026-12-14T14:47:00Z'
labels:
  - security
  - toolchain
dependencies: []
priority: high
ordinal: 588000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The Dockerfile pinned python:3.14-slim@sha256:cea0e604 (merged 2026-11-17): Python 3.14.6 on Debian 13.6, with 3 critical and 56 high OS vulnerabilities that have a Debian fix (Trivy 0.69.3). renovate.json's python rules from #1813 (2026-11-20) grouped every python update into one branch and required approval for minor and major, so the base image's digest update waited behind the Python 3.15 approval in the Dependency Dashboard. The 7-day release age was not the blocker. No ADR covered how base-image updates move.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Python patch and base-image digest updates reach a Renovate branch without dashboard approval, under the 7-day release age; minor and major Python upgrades have their own branch, created on approval (renovate-config-validator; the Dependency Dashboard after merge)
- [x] #2 The image builds on python:3.14-slim@sha256:38252129 (Python 3.14.11, Debian 13.8); Trivy 0.69.3 reports no critical OS finding and no pip
- [x] #3 decisions/toolchain.md has the base-image rule, the dated security exemption, a Checks line and a Changes line
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-10 (human, as recommended: OQ1 bump now as a dated security exemption, OQ2 Python patch updates without approval, OQ3 a Trivy PR gate as follow-up SEC.1e). Plan: /workspace/tmp/sec-1d/plan.md (untracked).
1. renovate.json: 'python runtime' group for python patch, digest, pin, pinDigest (no approval, preset 7-day age); 'python runtime upgrade' group for minor and major with dashboardApproval, its own branch.
2. Dockerfile: both FROM lines to python:3.14-slim@sha256:38252129 (pushed 2026-12-09), the dated security exemption.
3. decisions/toolchain.md: Base image paragraph, Checks line, Changes line.
Stacked on TASK-202 (#1973), which edits the same files.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10: implemented on #1973 (e78f67b3). renovate-config-validator (renovate 41): valid. Image built locally: Python 3.14.11, Debian 13.8, no pip, app imports (fastapi, slack_bolt, boto3, structlog) from /app/.venv. Trivy 0.69.3: 0 critical; findings with a fix: 2 low (was 3 critical, 56 high, 127 medium, 66 low on cea0e604); no library finding. Gates: ruff clean, mypy 28 errors in 8 files (baseline), pytest 9903 passed. Open: AC #1's dashboard half after merge (a python-runtime branch with no approval box; python-runtime-upgrade under Pending Approval).

2026-12-14: AC #1's dashboard half read on the Dependency Dashboard: renovate/python-runtime (python:3.14-slim digest) is under Pending Status Checks, the release age, with no approval needed; renovate/python-runtime-upgrade (3.15) is under Pending Approval.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Python patch and base-image digest updates reach a Renovate branch without approval under the 7-day age; minor and major upgrades need approval; the stale base digest was bumped (#1974).
<!-- SECTION:FINAL_SUMMARY:END -->
