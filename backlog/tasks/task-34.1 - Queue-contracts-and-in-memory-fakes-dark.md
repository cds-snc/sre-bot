---
id: TASK-34.1
title: Queue contracts and in-memory fakes (dark)
status: To Do
assignee: []
created_date: '2026-12-17T17:34:00Z'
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
- [ ] #1 QueueService Protocol and QueueMessage live in app/contracts/queue/ and import nothing else from app
- [ ] #2 The in-memory fake passes the queue conformance suite: visibility timeout, receive count, move to its DLQ after maxReceiveCount, delay, change_visibility
- [ ] #3 Outbox.entry builds a MustNotExist put for a deterministic entry id; a second entry with the same id is reported as a conflict by write_atomically on both record stores
- [ ] #4 A second handler registered for one message type fails at startup
- [ ] #5 QueueMessage parsing rejects an unknown type, a missing attribute or an extra payload field
<!-- AC:END -->
