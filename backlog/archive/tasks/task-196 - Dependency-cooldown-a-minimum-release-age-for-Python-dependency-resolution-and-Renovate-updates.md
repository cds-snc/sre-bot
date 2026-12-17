---
id: TASK-196
title: >-
  Dependency cooldown: a minimum release age for Python dependency resolution
  and Renovate updates
status: Done
assignee:
  - '@me'
created_date: '2026-11-26T13:18:00Z'
updated_date: '2026-11-30T16:06:00Z'
labels:
  - toolchain
  - security
dependencies: []
references:
  - decisions/toolchain.md
  - decisions/dependency-scanning.md
priority: medium
ordinal: 553000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Proposed at TASK-37.2.1 planning (P4, human-approved 2026-11-26). No ADR or repo rule sets a minimum release age today: toolchain.md keeps loose constraints in pyproject.toml and exactness in uv.lock, renovate.json has no minimumReleaseAge, and there is no Dependabot config. Practice: a 7-day cooldown would have blocked 8 of 10 recent supply-chain attacks (https://blog.yossarian.net/2025/11/21/We-should-all-be-using-dependency-cooldowns); uv supports exclude-newer as a relative duration from 0.9.17, with per-package exemptions through exclude-newer-package (https://docs.astral.sh/uv/reference/settings/); Renovate minimumReleaseAge (https://docs.renovatebot.com/key-concepts/minimum-release-age/).

Scope: [tool.uv] exclude-newer = "7 days" in app/pyproject.toml, with the uv version floor it needs; Renovate minimumReleaseAge for pip and uv managers; the escape hatch for a security fix (a per-package exemption, recorded with its reason); a decisions/toolchain.md amendment with the rule and its sources.

Single PR from origin/main, any lane. app/pyproject.toml is shared with Lane A, so whichever PR merges second rebases and keeps both sides. Interim rule until it lands: a new dependency locks the newest release at least 7 days old (TASK-37.2.1).
Production: none (resolution policy). One git revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 app/pyproject.toml sets a 7-day exclude-newer and uv lock --check passes in CI (check)
- [x] #2 Renovate holds Python updates for the same minimum release age (review)
- [x] #3 decisions/toolchain.md records the cooldown, its exemption rule for security fixes and its sources (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-11-30, awaiting approval). Base: origin/main abeff06e. Single PR, six files plus this task file, about 100 lines; size gate passes. No domain model, so the evolution gate does not apply. No Python code, so no new tests: the evidence is commands and one negative check.

Steps
1. app/pyproject.toml (AC 1): [tool.uv] before [tool.ruff] with required-version = ">=0.12.12" and exclude-newer = "7 days". 0.9.17 is the first version that honours a relative value; 0.12.10 fixes --locked and --check cases; 0.12.12 keeps files uploaded after the cutoff out of the lock.
2. app/uv.lock (AC 1): plain uv lock, no --upgrade. The diff must be the [options] block only; no version moves.
3. renovate.json (AC 2): packageRule matchDatasources ["pypi"], minimumReleaseAge "7 days". The shared cds-snc preset already sets 7 days for major, minor, patch and digest; this makes the rule this repository's own. lockFileMaintenance is not matched: it has no release timestamp to wait on, and uv applies its own cutoff.
4. decisions/toolchain.md (AC 3): the cooldown, the dated exemption, the uv floor, the rule that uv itself is pinned (Migration: TASK-202, tolerated until closed), a Checks line, a Changes line, two or three sources (governance.md).
5. docs/runbooks/lock-a-security-fix-inside-the-cooldown.md (AC 3): the exemption steps. governance.md keeps procedures out of records.
6. decisions/dependency-scanning.md (AC 3, cascade rule): "Renovate is unaffected" gains the cooldown interaction; the tool sentence becomes a requirement (reads uv.lock and reports severity, chosen at TASK-66 planning); a Changes line.

Exemption rule: exclude-newer-package = { pkg = "<timestamp just after the fix's upload>" }, never false, for a security fix only; a comment with the advisory id, reason and remove-after date. Choose the lowest fixed version. Remove it when the locked version is 7 days old: earlier removal downgrades it or fails to lock, and a stale one holds back later releases. Packages pinned to each other may both need one.

Traceability: AC 1 <- steps 1, 2 <- make lock-check, uv sync --locked. AC 2 <- step 3 <- JSON parse, review. AC 3 <- steps 4-6 <- review.
Checks: happy, uv lock --check passes; boundary, dated exemption locks and passes --check (scratch copy); failure, a floor newer than the cutoff does not lock (scratch copy); failure, uv below the floor stops. make checks, then mypy and pytest once each under the shared lock.

Assumptions and doubts
- Renovate raises a vulnerability PR without waiting (documented default, not observed here: the security PRs checked were for releases older than 7 days). uv then refuses a version younger than 7 days, so that PR needs an exemption.
- The uv version hosted Renovate runs is at or above the floor. Verify on the first Renovate PR after the merge.

Blast radius: no runtime code or package version changes, but app/ is not in the deploy workflow's ignored paths, so the merge rebuilds and deploys the image. A uv below the floor stops the build before deploy. One git revert undoes it.
Overlaps: W3 and Lane A's #1901 edit other lines of app/pyproject.toml; W3 and #1906 edit app/uv.lock. Whichever merges second rebases and runs uv lock.
Change notice: contributor FYI (uv floor, exemption runbook).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented as plan v2 (human-approved 2026-11-30), plus one cascade edit: decisions/sdk-typing.md no longer names pip-audit.
Evidence: uv lock changed only the [options] block of app/uv.lock. make lock-check (the command CI runs through make install-ci) and uv sync --locked pass; uv lock --check passes on 0.12.12 and 0.13.7 and 0.12.11 stops at the floor. Scratch copies: a floor newer than the cutoff does not lock; the runbook's exemption locks the new version and passes --check. renovate.json parses as JSON; Renovate itself has not run on it. ruff clean; the four make checks pass; mypy 33 errors, no Python file changed; pytest 8518 passed.
After the merge, on the first Renovate PR that updates uv.lock: confirm Renovate's uv is at or above the floor (no human step before the merge).
TASK-202 created (pin uv). TASK-66 re-scoped: scanner chosen by requirement, failure message links the runbook. The interim 7-day rule (TASK-37.2.1, TASK-197.2) is replaced by the enforced one.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Python dependencies resolve only from releases at least 7 days old (uv exclude-newer, matching Renovate rule), with a uv floor, dated exemptions for security fixes and a runbook. toolchain.md and dependency-scanning.md amended; TASK-202 created and TASK-66 re-scoped.
<!-- SECTION:FINAL_SUMMARY:END -->
