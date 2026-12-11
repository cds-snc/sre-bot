---
id: TASK-171.2
title: >-
  Sentinel forwarder for the audit stream: the organisation's sentinel_forwarder
  module and one CloudWatch subscription filter; inputs from SSM
status: To Do
assignee: []
created_date: '2026-12-10T21:38:00Z'
updated_date: '2026-12-11T00:07:00Z'
labels:
  - integrations
  - security
  - terraform
dependencies:
  - TASK-171.1
parent_task_id: TASK-171
priority: high
ordinal: 591000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0e.2 (TASK-171 plan v3). Production, terraform. Waits on: the human's Sentinel repository PR (the rule's input stream is the forwarder's CloudWatch shape, three data flows, Monitoring Metrics Publisher for the hub identity, 2-year retention), the hub admitting the bot's forwarder role, and the SSM parameter values set by the human. Planned when those exist.
<!-- SECTION:DESCRIPTION:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 (TASK-25.7): the subscription filter selects the logger values tests/integration/infrastructure/logging/test_logging_sentinel_tables_line_fields.py pins (security_audit, sentinel_legacy); the legacy data flow also maps RequestId from request_id (observability.md 2026-12-11), one more column in the Sentinel repository PR.
<!-- SECTION:NOTES:END -->
