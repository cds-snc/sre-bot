---
id: TASK-202
title: Pin uv itself in the image build and CI, under the dependency cooldown
status: Done
assignee: []
created_date: '2026-11-30T15:46:00Z'
updated_date: '2026-12-14T14:47:00Z'
labels:
  - toolchain
  - security
dependencies:
  - TASK-196
references:
  - decisions/toolchain.md
  - Dockerfile
  - .github/workflows/ci_code.yml
priority: medium
ordinal: 556000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Created at TASK-196 planning (human-approved 2026-11-30). The Dockerfile runs pip install uv and ci_code.yml runs pipx install uv: both fetch the newest uv at build time, so the tool that enforces the 7-day cooldown has none itself, and two builds of one commit can use different uv versions. [tool.uv] required-version is a minimum, not a pin. decisions/toolchain.md holds the rule (uv is pinned in the image build and in CI and moves by a Renovate PR under the same cooldown) and tolerates today's state until this task.

Scope: pin uv in the Dockerfile builder stage and in ci_code.yml. Assess bin/backlog_issue_sync.py, whose inline dependency (pyyaml) sets no exclude-newer. Planning chooses the mechanism:
- COPY --from=ghcr.io/astral-sh/uv:<version>@sha256:<digest> (uv's Docker guide). First check that Renovate gets a release timestamp from GHCR: with its default of requiring one, minimumReleaseAge could hold uv updates indefinitely.
- A hash-pinned install from PyPI, whose datasource has release timestamps.
CI: astral-sh/setup-uv pinned by SHA with an explicit version, or the same hash-pinned install. One source for the version where possible.
Sources: https://docs.astral.sh/uv/guides/integration/docker/, https://docs.astral.sh/uv/guides/integration/github/, https://cheatsheetseries.owasp.org/cheatsheets/CI_CD_Security_Cheat_Sheet.html

Single PR from origin/main, any lane. TASK-44 (repo-root layout) also edits the Dockerfile and CI.
Blast radius: the production image build; a defect fails the build before deploy. One git revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The image build installs a pinned uv version, verified by digest or hash (check)
- [x] #2 CI installs a pinned uv version, verified by checksum or hash (check)
- [x] #3 Renovate proposes uv updates under the 7-day cooldown, shown by a PR or its dependency dashboard (review)
- [x] #4 decisions/toolchain.md drops the tolerated line for unpinned uv (review)
- [x] #5 The runtime image holds no pip: Trivy 0.69.3, the scanner the SBOM upload uses, lists no pip package and no pip vulnerability in the built image (check)
- [x] #6 bin/backlog_issue_sync.py resolves its inline dependency under the 7-day cooldown ([tool.uv] exclude-newer in its script metadata) (check)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-10 (human: pin uv as planned, and remove the base image's pip found through Dependabot alert #403, GHSA-qwm4-qh6w-59xr).
1. Dockerfile builder: COPY --from=docker.io/astral/uv:0.13.12@sha256:9a080616... /uv /bin/uv instead of pip install uv. Docker Hub's astral/uv carries the same digest as ghcr.io/astral-sh/uv (checked); Renovate's docker datasource dates only Docker Hub tags, and the org preset's minimumReleaseAge (7 days) with the default timestamp-required would hold an undatable GHCR update forever. 0.13.12 is the newest uv at least 7 days old (2026-12-01).
2. Runtime stage: /usr/local/bin/python -m pip uninstall pip (the venv's python is first on PATH and has no pip).
3. ci_code.yml: astral-sh/setup-uv v10.4.2 by SHA, version 0.13.12, cache off; it verifies the download's SHA-256.
4. renovate.json: one group 'uv' over astral-sh/uv, astral/uv, docker.io/astral/uv, so both pins move in one PR; the org preset already gives every update a 7-day release age.
5. bin/backlog_issue_sync.py: [tool.uv] exclude-newer = '7 days' in its script metadata.
6. decisions/toolchain.md: mechanism in the cooldown paragraph, checks, the uv tolerance dropped, Changes line.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10: moved into the security block (doc-11 row SEC.1c) after TASK-212 and TASK-160: an unpinned installer is a pipeline-poisoning path.

2026-12-10: implemented. Image built locally: uv absent from the runtime, pip absent, the app venv imports. Trivy 0.69.3: base image python:3.14-slim@cea0e604 lists pip 26.1.2 (CVE-2026-13346, medium); the new image lists no pip (the ensurepip bundled wheel is not counted as installed). Renovate config validator (renovate 41): valid. renovate --platform=local stops at an interactive prompt, so AC #3 is checked after merge on the Dependency Dashboard (a 'uv' group entry or PR). setup-uv is a built-in github-actions update target (version input). Gates: ruff clean, mypy 28 errors in 8 files (baseline), pytest 9903 passed; tests reading the Dockerfile and CI (bin, tooling) 527 passed. Found, out of scope: the pinned base digest (2026-11-17, Debian 13.6) has 3 critical and 56 high OS findings with a Debian fix; the current python:3.14-slim (Debian 13.8, pushed 2026-12-09) has none critical and 5 fixable; Renovate's 7-day age counts from the tag's last push, so a tag re-pushed within a week never matures.

2026-12-14: AC #3 shown by Renovate's uv PR #1997: 0.13.12 to 0.13.13 in CI and the Dockerfile stage, released 2026-12-04, opened 2026-12-12, with 0.13.15 held as pending under the cooldown.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
uv is pinned by digest or checksum in the image build and CI, the runtime image holds no pip, and Renovate proposes uv updates under the 7-day cooldown (#1973, shown by #1997).
<!-- SECTION:FINAL_SUMMARY:END -->
