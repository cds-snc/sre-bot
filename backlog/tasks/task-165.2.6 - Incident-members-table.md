---
id: TASK-165.2.6
title: Incident members table
status: To Do
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-17T17:46:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.2.1
parent_task_id: TASK-165.2
ordinal: 605000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Sixth slice of TASK-165.2, terraform only. An empty table, applied before the code that uses it.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The members table exists in production, empty, with its keys matching the declaration planned for TASK-165.2.7.
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-17T17:46:00Z

---

2026-12-17 (TASK-34.2): the shared task policy sre-botSecretsManagerKeyRetrieval (iam.tf) renders to about 5,950 of IAM's 6,144 managed-policy characters after the outbox table. Before adding the incident members table here, split it: the DynamoDB table and index statements into their own policy attached to the task role, as sre-botWorkQueue was split for SQS.

---
<!-- COMMENTS:END -->
