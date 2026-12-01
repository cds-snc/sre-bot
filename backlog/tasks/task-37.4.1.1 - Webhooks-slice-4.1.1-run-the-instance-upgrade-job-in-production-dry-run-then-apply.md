---
id: TASK-37.4.1.1
title: >-
  Webhooks slice 4.1.1: run the instance upgrade job in production (dry run,
  then apply)
status: To Do
assignee: []
created_date: '2026-12-01T15:42:00Z'
updated_date: '2026-12-01T15:42:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-37.4.1
priority: high
ordinal: 562000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Configuration PRs only, as TASK-145.7.8. After TASK-37.4.1 has deployed: one PR sets [webhooks] upgrade_mode = "dry_run" in production.toml; the human reads the report (blockers listed, counts); a second PR sets "apply"; the human records the applied report. The mode stays on apply, or returns to off, per the README run procedure: the legacy create writes new records until TASK-37.6.2, so a run follows its removal.

Production: prod data, inert for callers. Revert: a PR setting the mode to off. Change notice: none.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The dry-run and apply reports are recorded as counts in the notes, with zero blockers and nothing pending (human run)
- [ ] #2 Legacy webhooks still deliver and toggle after the apply (check)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Precedent: TASK-145.7.8 (dry_run PR, report read, apply PR).
<!-- SECTION:NOTES:END -->
