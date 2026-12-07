---
id: TASK-145.12.5
title: Delete the incident list's channel-id fallback
status: To Do
assignee: []
created_date: '2026-12-07T18:37:00Z'
updated_date: '2026-12-07T21:01:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.12.3
  - TASK-145.12.6
references:
  - decisions/workplace-systems.md
parent_task_id: TASK-145.12
priority: medium
ordinal: 570000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L11b.1. Once TASK-145.12.3's first production apply report is recorded (every row of the list sheet carries its incident id in column F, and the daily rebuild keeps it so), the channel-id fallback that finds a legacy row through its channel link is dead: delete it (TASK-145.12.1 ruling R1). Single PR from an up-to-date main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 row_index_for and channel_id_from_row_formula in core/adapters/list_rows.py no longer fall back to the channel; GoogleSheetsIncidentListProjection reads only column F to find a row and update_status no longer writes F; the rebuild's planning keys rows by F only; their tests and docstrings follow
- [ ] #2 The production apply report it relies on is cited in the notes (no row found by channel, no unmatched row left that should be keyed)
- [ ] #3 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07: the key moves to column K (TASK-145.12.6). The fallbacks to delete are both: an incident id in F (rows written 2026-11-16 to the TASK-145.12.6 deploy) and the channel in E; delete them once the first production apply has written K on every row.
<!-- SECTION:NOTES:END -->
