---
id: TASK-34.3
title: SQS adapter, DynamoDB outbox store and the [queue] settings (dark)
status: To Do
assignee: []
created_date: '2026-12-17T17:34:00Z'
updated_date: '2026-12-17T17:35:00Z'
labels:
  - infrastructure
  - reliability
dependencies:
  - TASK-34.1
references:
  - decisions/reliability.md
parent_task_id: TASK-34
priority: high
ordinal: 648000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-34 D3, D5, D11, D12: app/infrastructure/queue/ with the SQS QueueService adapter (boto3, URL resolved on first use, no boot network I/O), the DynamoDB outbox store over the records contract (pending query on the sparse GSI, guarded clear of pending_since), the [queue] settings slice (queue_name, outbox_table_name, visibility_timeout_seconds, wait_time_seconds, relay_interval_seconds, outbox_stale_seconds, dedup_ttl_seconds, enabled), a per-use record TTL on the idempotency factory (as get_lease_store does for leases), registry wiring and the import-linter entry next to records and coordination.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The SQS adapter passes the queue conformance suite on moto
- [ ] #2 The outbox store lists pending entries oldest first and a guarded clear by a second sender reports a conflict, on both record stores
- [ ] #3 Boot fails when dedup_ttl_seconds is under the DLQ retention plus margin
- [ ] #4 make check-import-contracts and check-settings-key-ownership pass with the new slice
<!-- AC:END -->
