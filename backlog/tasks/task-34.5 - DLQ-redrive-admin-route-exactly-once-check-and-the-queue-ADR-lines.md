---
id: TASK-34.5
title: DLQ redrive admin route, exactly-once check and the queue ADR lines
status: Done
assignee: []
created_date: '2026-12-17T17:34:00Z'
updated_date: '2026-12-17T19:18:00Z'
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
- [x] #1 The redrive route answers 401 without a principal, 403 without the admin permission, and 202 with the move task id, writing an audit record
- [x] #2 A check fails the build on an exactly-once claim in app/ or decisions/, with an allow list for lines that deny it
- [x] #3 The ADR lines and their Changes entries name TASK-34
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Verified: tests/unit/capabilities/queue/test_queue_admin_redrive_route.py (401, 403, 202 with the task handle and an applied audit event queue.dead_letter.redrive; 409 INVALID_STATE while a move runs, audited as refused); tests/unit/infrastructure/queue/test_queue_sqs_redrive_start.py (Stubber: ListMessageMoveTasks then StartMessageMoveTask from the DLQ arn); bin/check_exactly_once.py with app/bin/exactly_once_allowed.txt, make check-exactly-once and its ci_code.yml step (tests/unit/bin/test_bin_exactly_once_check.py, the repository passes); the claim in app/capabilities/oncall/README.md reworded. ADR lines with TASK-34: reliability.md (Queuing: built, envelope, commands, consumer and dedup window, replay, ingress queues; Outbox: built; Migration 2026-12-17), plugin-architecture.md (queue contract built, pub-sub not), lifecycle.md (phase 6 and shutdown, current code, tickets), deployment.md (Queues). capabilities/queue made with bin/new_package (shared area, planned consumer TASK-165.2.5 baselined in package_shape.txt); queue.admin is granted to no role.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
capabilities/queue with POST /api/v1/admin/queue/redrive (queue.admin, audited), the exactly-once check in CI, and the ADR lines.
<!-- SECTION:FINAL_SUMMARY:END -->
