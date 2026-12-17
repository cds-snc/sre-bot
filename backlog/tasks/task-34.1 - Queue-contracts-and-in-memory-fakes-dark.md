---
id: TASK-34.1
title: Queue contracts and in-memory fakes (dark)
status: Done
assignee: []
created_date: '2026-12-17T17:34:00Z'
updated_date: '2026-12-17T19:18:00Z'
labels:
  - infrastructure
  - reliability
dependencies: []
references:
  - decisions/reliability.md
  - decisions/cloud-portability.md
parent_task_id: TASK-34
priority: high
ordinal: 646000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-34 D6, D9, D10, D12: contracts/queue/ with the QueueService Protocol (send with delay up to 900 s, receive, delete, change_visibility), the CloudEvents-shaped QueueMessage frozen dataclass, the Outbox facade (entry() returns a RecordWrite for the producer's write_atomically batch; flush()), the handler registry and the register_queue_handlers hookspec, the in-memory queue fake and the conformance suite. No consumer: a baseline entry of the shape check naming TASK-165.2.5. Ships in the dark PR with TASK-34.3 to 34.5 and item 0's docs-cleanup patch.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 QueueService Protocol and QueueMessage live in app/contracts/queue/ and import nothing else from app
- [x] #2 The in-memory fake passes the queue conformance suite: visibility timeout, receive count, move to its DLQ after maxReceiveCount, delay, change_visibility
- [x] #3 Outbox.entry builds a MustNotExist put for a deterministic entry id; a second entry with the same id is reported as a conflict by write_atomically on both record stores
- [x] #4 A second handler registered for one message type fails at startup
- [x] #5 QueueMessage parsing rejects an unknown type, a missing attribute or an extra payload field
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation decisions Q1-Q12 approved 2026-12-17 (human); text in /workspace/tmp/task-34/dark-pr-decisions.md. Verified: contracts/queue imports only contracts (import-linter contract (c), lint-imports 21 kept); the queue conformance suite (tests/integration/infrastructure/queue/test_queue_service_conformance.py) passes on the in-memory fake and on SQS (moto), with its enrollment test; Outbox.entry is a MustNotExist put and a second entry with the same id is an EXISTS conflict on both record stores (test_queue_outbox_conformance.py); a duplicate handler raises DuplicateQueueHandlerError, and two plugins registering one type stop the startup (tests/unit/contracts/queue/test_queue_handler_registry_register.py, tests/unit/server/test_server_queue_host_start.py); parsing refuses an unknown type, a missing attribute and an extra field (tests/unit/contracts/queue/test_queue_message_parse.py). Placement: QueueHandlerTable lives in contracts/queue/registry.py beside its Protocol (pure logic, like the IdempotencyStore facade), so check-fake-coverage reads it as a registrar, not a hosting contract. The correlation id travels as the CloudEvents extension correlationid (extension names are lowercase letters and digits only).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
contracts/queue: QueueService and DeadLetterRedrive Protocols, the CloudEvents-shaped QueueMessage with its strict parser, the Outbox facade over the records contract, and the handler registry with the register_queue_handlers hookspec; the in-memory fakes and one conformance suite over the fake and SQS.
<!-- SECTION:FINAL_SUMMARY:END -->
