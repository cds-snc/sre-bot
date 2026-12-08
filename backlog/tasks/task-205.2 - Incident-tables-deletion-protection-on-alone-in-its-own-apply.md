---
id: TASK-205.2
title: 'Incident tables: deletion protection on, alone in its own apply'
status: To Do
assignee: []
created_date: '2026-12-08T20:41:00Z'
labels:
  - incident
  - terraform
dependencies:
  - TASK-205.1
references:
  - decisions/deployment.md
parent_task_id: TASK-205
priority: high
type: chore
ordinal: 576000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L11c.2. After TASK-205.1's apply has succeeded: deletion_protection_enabled = true on incidents, sre_bot_incident_timeline, sre_bot_incident_status_updates and sre_bot_incident_bindings, and nothing else, so the provider's UpdateTable carries only DeletionProtectionEnabled (decisions/deployment.md Protection). The declaration test checks protection again. Closes TASK-205 with its AC #3 (deploy-checks and describe-table).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 terraform/dynamodb.tf: deletion_protection_enabled = true on the four incident tables is the only change; the plan comment shows four in-place updates of that attribute alone
- [ ] #2 test_incident_core_tables_capacity_declaration.py checks deletion protection on the four tables
- [ ] #3 ruff, the targeted test, the make checks, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
- [ ] #4 After merge: the Terraform Apply run succeeds and describe-table shows DeletionProtectionEnabled true on the four tables (human)
<!-- AC:END -->
