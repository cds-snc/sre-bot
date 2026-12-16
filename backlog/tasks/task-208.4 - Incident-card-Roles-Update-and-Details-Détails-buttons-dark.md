---
id: TASK-208.4
title: 'Incident card: Roles, Update and Details / Détails buttons (dark)'
status: To Do
assignee: []
created_date: '2026-12-15T23:44:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.3
parent_task_id: TASK-208
priority: medium
ordinal: 619000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 4 of TASK-208 (plan v3, D8). Action handlers registered at startup with ids incident.response.card.*: Roles opens the roles modal, Update opens the existing update modal (status, severity), Details / Détails opens the show modal; each in the clicker's language and through the incident's existing checks. One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Details / Détails opens the central incident modal (show) in the clicker's language
- [ ] #2 Roles and Update open the existing modals in the clicker's language, with the same checks as their commands
- [ ] #3 Each action id is registered once at startup (a duplicate aborts boot)
- [ ] #4 ruff, the make checks, mypy and pytest tests --ignore=tests/smoke pass, output in the notes
<!-- AC:END -->
