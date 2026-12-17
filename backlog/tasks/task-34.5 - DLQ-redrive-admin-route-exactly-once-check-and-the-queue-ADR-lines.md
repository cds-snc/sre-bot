---
id: TASK-34.5
title: DLQ redrive admin route, exactly-once check and the queue ADR lines
status: To Do
assignee: []
created_date: '2026-12-17T17:34:00Z'
updated_date: '2026-12-17T17:35:00Z'
labels:
  - infrastructure
  - reliability
dependencies:
  - TASK-34.4
references:
  - decisions/reliability.md
  - decisions/webhooks.md
parent_task_id: TASK-34
priority: high
ordinal: 650000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-34 D13 and AC #3/#4: POST /api/v1/admin/queue/redrive on the webhooks admin pattern (bearer, Authorizer admin permission, audit record), calling StartMessageMoveTask from the DLQ to the work queue; the grep check for exactly-once claims in code and docs; ADR lines: reliability.md (queue settings, alarms, envelope, relay, dedup window, commands vs events, ingress queues), plugin-architecture.md:72 (queue contract built, pub-sub not), lifecycle.md (consumer host), deployment.md (queue conventions).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The redrive route answers 401 without a principal, 403 without the admin permission, and 202 with the move task id, writing an audit record
- [ ] #2 A check fails the build on an exactly-once claim in app/ or decisions/, with an allow list for lines that deny it
- [ ] #3 The ADR lines and their Changes entries name TASK-34
<!-- AC:END -->
