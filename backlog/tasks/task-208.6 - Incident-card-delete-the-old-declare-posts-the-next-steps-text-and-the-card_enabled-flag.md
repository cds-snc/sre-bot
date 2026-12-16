---
id: TASK-208.6
title: >-
  Incident card: delete the old declare posts, the next-steps text and the
  card_enabled flag
status: To Do
assignee: []
created_date: '2026-12-15T23:44:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.5
parent_task_id: TASK-208
priority: medium
ordinal: 621000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 6 of TASK-208 (plan v3). Deletion only (not bound by the size gate). Prepared in TASK-208.5's session, its PR open meanwhile; merges after migration.md step 5's exit criterion: 208.5 deployed 7 days, no revert, at least one production declare on the card. Deletes the report, Meet, severity, source-alert, on-call-unavailable and next-steps posts, their catalogue keys (next steps and Quick actions included) and the card_enabled flag; the card becomes unconditional.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The six old posts, their catalogue keys and card_enabled are deleted; declare always posts the card
- [ ] #2 The exit criterion (7 days deployed, no revert, one production declare on the card) is recorded in the notes before the merge
- [ ] #3 ruff, the make checks, mypy and pytest tests --ignore=tests/smoke pass, output in the notes
<!-- AC:END -->
