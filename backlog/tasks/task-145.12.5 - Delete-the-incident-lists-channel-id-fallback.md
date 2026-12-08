---
id: TASK-145.12.5
title: Delete the incident list's channel-id fallback
status: To Do
assignee: []
created_date: '2026-12-07T18:37:00Z'
updated_date: '2026-12-08T15:27:00Z'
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
Row 18.L11b.1. Once TASK-145.12.3's first production apply report is recorded (every row of the list sheet carries its incident id in column K, and the daily rebuild keeps it so), the two fallbacks that find a row without its key in K are dead: an incident id in column F (rows written 2026-11-16 to the TASK-145.12.6 deploy, where F now holds the impact start) and the channel link in E (legacy rows; TASK-145.12.1 ruling R1). Delete both. Single PR from an up-to-date main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 row_index_for in core/adapters/list_rows.py finds a row by column K only (no id-in-F and no channel fallback) and channel_id_from_row_formula is deleted with its last caller; GoogleSheetsIncidentListProjection reads only column K to find a row and no longer rewrites A:K after a fallback match; plan_rebuild keys rows by K only (found_by_f and found_by_channel leave ListRebuildPlan and the rebuild report); their tests and docstrings follow
- [ ] #2 The production apply report it relies on is cited in the notes (no row found by F or by channel, no unmatched row left that should be keyed)
- [ ] #3 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07: the key moves to column K (TASK-145.12.6). The fallbacks to delete are both: an incident id in F (rows written 2026-11-16 to the TASK-145.12.6 deploy) and the channel in E; delete them once the first production apply has written K on every row.
<!-- SECTION:NOTES:END -->
