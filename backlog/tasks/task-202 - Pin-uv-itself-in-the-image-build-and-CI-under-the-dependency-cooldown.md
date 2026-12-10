---
id: TASK-202
title: Pin uv itself in the image build and CI, under the dependency cooldown
status: To Do
assignee: []
created_date: '2026-11-30T15:46:00Z'
updated_date: '2026-12-10T16:10:00Z'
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
- [ ] #1 The image build installs a pinned uv version, verified by digest or hash (check)
- [ ] #2 CI installs a pinned uv version, verified by checksum or hash (check)
- [ ] #3 Renovate proposes uv updates under the 7-day cooldown, shown by a PR or its dependency dashboard (review)
- [ ] #4 decisions/toolchain.md drops the tolerated line for unpinned uv (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10: moved into the security block (doc-11 row SEC.1c) after TASK-210 and TASK-160: an unpinned installer is a pipeline-poisoning path.
<!-- SECTION:NOTES:END -->
