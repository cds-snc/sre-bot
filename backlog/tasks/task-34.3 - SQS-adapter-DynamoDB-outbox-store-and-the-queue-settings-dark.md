---
id: TASK-34.3
title: SQS adapter, DynamoDB outbox store and the [queue] settings (dark)
status: Done
assignee: []
created_date: '2026-12-17T17:34:00Z'
updated_date: '2026-12-17T19:18:00Z'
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
- [x] #1 The SQS adapter passes the queue conformance suite on moto
- [x] #2 The outbox store lists pending entries oldest first and a guarded clear by a second sender reports a conflict, on both record stores
- [x] #3 Boot fails when dedup_ttl_seconds is under the DLQ retention plus margin
- [x] #4 make check-import-contracts and check-settings-key-ownership pass with the new slice
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Verified: the SQS adapter passes the queue conformance suite on moto; pending entries list oldest first and a guarded clear by a second sender reports the conflict on both record stores (test_queue_outbox_conformance.py); a dedup window under the DLQ retention plus margin fails the slice load and the lifespan configuration phase (test_queue_settings_load.py, tests/integration/server/test_lifespan_hosting_slice_validation.py); lint-imports and check-settings-key-ownership pass. The outbox store is the Outbox facade in contracts/queue over RecordStore, not a separate infrastructure class, so one implementation serves both record stores. Settings: [queue] in base.toml (enabled false) with the terraform copies dead_letter_retention_seconds, max_receive_count, visibility_timeout_seconds pinned equal to terraform/variables.tf; wait_time_seconds is at least 1 so the consumer never spins. build_idempotency_store(record_ttl_seconds, in_progress_ttl_seconds) in coordination/factory.py. get_aws_client gained an sqs overload and a read_timeout_seconds override (the long poll's wait plus [aws] read_timeout_seconds). QueueService, DeadLetterRedrive and Outbox are core services in server/services.py; infrastructure.queue joined import-linter contract (k).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
infrastructure/queue: SQS adapters for the work queue and the dead-letter redrive (URLs resolved on first use), the [queue] settings slice with its boot checks, the per-use idempotency store, and the core-service wiring.
<!-- SECTION:FINAL_SUMMARY:END -->
