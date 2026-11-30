---
id: TASK-145.9.2.2
title: >-
  Incident core: async TimelineStore append and remove, captured entry id,
  message read and activity read, dark
status: To Do
assignee: []
created_date: '2026-11-30T14:58:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.9.2.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.2
priority: medium
ordinal: 557000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L10b.2. Steps in TASK-145.9.2's plan, section 3, L10b.2. No consumer yet.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 TimelineStore is async with append and remove, its record and in-memory implementations held to one parity suite; existing severity entries unchanged
- [ ] #2 captured_entry_id is a uuid5 over system, tenant, conversation and message id; a re-capture derives the same key
- [ ] #3 A port reads one message by id as the legacy capture renders it, and one says whether a person posted since a time, reading every page
- [ ] #4 ruff, mypy, lint-imports, the make checks and pytest pass
<!-- AC:END -->
