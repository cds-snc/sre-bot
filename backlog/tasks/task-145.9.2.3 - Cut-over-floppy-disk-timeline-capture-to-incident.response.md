---
id: TASK-145.9.2.3
title: Cut over floppy-disk timeline capture to incident.response
status: To Do
assignee: []
created_date: '2026-11-30T14:58:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.9.2.2
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.2
priority: medium
ordinal: 558000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L10b.3, production. Steps in TASK-145.9.2's plan, section 3, L10b.3; named changes N1-N3. Waits on the human's answers to OQ2, OQ3 and OQ9 of that plan.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The capture pins pass; only the assertions of named change N1 are edited, citing the ruling
- [ ] #2 Capture and removal write the record and the report through core; the legacy capture handlers, incident_document.py and their tests are deleted
- [ ] #3 The report's document read is classified (404 NOT_FOUND, 403 UNAUTHORIZED, timeout TIMEOUT) and incident-management.md's report-errors line drops the exception
- [ ] #4 ruff, mypy, lint-imports, the make checks and pytest pass
<!-- AC:END -->
