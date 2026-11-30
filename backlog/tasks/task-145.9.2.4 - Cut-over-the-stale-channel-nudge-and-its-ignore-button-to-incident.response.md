---
id: TASK-145.9.2.4
title: Cut over the stale-channel nudge and its ignore button to incident.response
status: To Do
assignee: []
created_date: '2026-11-30T14:58:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.9.2.3
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.2
priority: medium
ordinal: 559000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L10b.4, production. Steps in TASK-145.9.2's plan, section 3, L10b.4; named changes N4-N9. Waits on the human's answers to OQ4, OQ5, OQ6 and OQ8 of that plan.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The job registers through response's hookimpl, reads list_open and posts a Block Kit notice with one action id per button owner; scheduled_tasks.py no longer imports it
- [ ] #2 Run twice in one day, the job posts one notice per incident (delivers TASK-99 AC #2 for this job)
- [ ] #3 The ignore button is incident.response's for new notices and, through the value-scoped alias, for posted ones; the legacy ignore branch is deleted
- [ ] #4 The nudge and ignore pins pass; only the assertions of named changes N4, N5, N7 and N8 are edited, citing the ruling; ruff, mypy, lint-imports, the make checks and pytest pass
<!-- AC:END -->
