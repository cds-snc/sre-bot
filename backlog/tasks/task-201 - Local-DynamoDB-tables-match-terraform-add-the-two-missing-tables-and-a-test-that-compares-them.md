---
id: TASK-201
title: >-
  Local DynamoDB tables match terraform: add the two missing tables and a test
  that compares them
status: To Do
assignee: []
created_date: '2026-11-30T15:03:00Z'
labels:
  - tooling
  - devcontainer
dependencies: []
references:
  - terraform/dynamodb.tf
priority: medium
ordinal: 561000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Found 2026-11-27 and 2026-11-30: .devcontainer/dynamodb-create.sh lacks sre_bot_incident_bindings (hash incident_id, range binding_key, GSI by_conversation on conversation_id, projection ALL), so a local declare fails at attach_conversation, and sre_bot_webhook_inbox (Lane B's table). Nothing compares the script with terraform/dynamodb.tf. Precedent: TASK-83.3 provisions a table locally in its own task. Single PR from main, tooling and tests only. Re-check Lane B's open PRs for the inbox table at pickup.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Every table of terraform/dynamodb.tf is created by the script with the same key schema and indexes, and the script stays safe to run on an existing volume
- [ ] #2 A test fails when a terraform table, its keys or its indexes are missing from the script
- [ ] #3 The ADR that owns it states that a table's own task provisions it locally (file chosen at planning)
- [ ] #4 ruff and the targeted tests pass; a local declare attaches its conversation
<!-- AC:END -->
