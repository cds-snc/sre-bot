---
id: TASK-171.3
title: >-
  Retire the Data Collector path: delete the vendor client, its settings and
  parameters; the legacy envelope emitter moves to the audit capability
status: To Do
assignee: []
created_date: '2026-12-10T21:38:00Z'
updated_date: '2026-12-11T00:07:00Z'
labels:
  - integrations
  - security
dependencies:
  - TASK-171.2
parent_task_id: TASK-171
priority: high
ordinal: 592000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0e.3 (TASK-171 plan v3). Contract step after 24 h of rows in the three tables and the classic-table consumer check. Planned when TASK-171.2 is verified.
<!-- SECTION:DESCRIPTION:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 (TASK-25.7): when the legacy envelope emitter moves to the audit capability, repoint the log_to_sentinel import and the send_event stub in tests/integration/infrastructure/logging/test_logging_sentinel_tables_line_fields.py; the stub goes with the post.
<!-- SECTION:NOTES:END -->
