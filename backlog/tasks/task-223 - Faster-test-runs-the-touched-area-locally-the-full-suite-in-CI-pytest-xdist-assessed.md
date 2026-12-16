---
id: TASK-223
title: >-
  Faster test runs: the touched area locally, the full suite in CI, pytest-xdist
  assessed
status: To Do
assignee: []
created_date: '2026-12-16T15:44:00Z'
labels:
  - tooling
  - testing
dependencies: []
priority: medium
ordinal: 623000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The full local pytest takes about 7 minutes (11131 tests, 410 s on 4 cores, TASK-208.2) and duplicates CI, which runs make test (the full suite) on every pull request (.github/workflows/ci_code.yml). CLAUDE.md's Verification rule and the python-quality-gates skill still ask for one full local pytest at the end of every session, serialized across two lanes by flock. Human decision 2026-12-16: during sessions code changes run ruff and the targeted tests only; the full suite runs in CI on the PR. Scope: (1) write that rule into CLAUDE.md and .claude/skills/python-quality-gates/SKILL.md (shared with Lane A: a doc-11 open-decisions line first), defining 'targeted' as the changed tests plus the touched package's test directories, and a CI failure fixed on the PR branch like a review finding; decide whether full mypy stays local (about 70 s); (2) profile once with pytest --durations=25 and fix or mark the outliers; (3) assess pytest-xdist (-n auto, --dist loadfile or worksteal; https://pytest-xdist.readthedocs.io/en/stable/distribution.html): a one-off run proves the suite passes in parallel (per-process caches such as lru_cache settings and environment variables, order-dependent tests, sets used in parametrize: https://pytest-xdist.readthedocs.io/en/stable/known-limitations.html), then adopt it in make test and CI if it holds (estimated 2.5-3.5x on 4 cores). pytest-testmon is rejected: it does not see YAML or TOML changes (https://pypi.org/project/pytest-testmon/). Adding a dev dependency follows the Renovate cooldown. Plan at pickup (/plan-task).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 CLAUDE.md and the python-quality-gates skill state the session rule: ruff and the targeted tests during and at the end of a session, the full pytest in CI on the pull request; the targeted set is defined
- [ ] #2 A --durations=25 profile is recorded in the notes and the slowest outliers are fixed or explained
- [ ] #3 pytest-xdist is adopted in make test and CI with the suite passing in parallel, or rejected with the failing evidence in the notes
- [ ] #4 ruff, the make checks and the full pytest pass, output in the notes
<!-- AC:END -->
