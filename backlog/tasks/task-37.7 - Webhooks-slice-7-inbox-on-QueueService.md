---
id: TASK-37.7
title: 'Webhooks slice 7: inbox on QueueService'
status: To Do
assignee: []
created_date: '2026-11-25T20:49:00Z'
updated_date: '2026-12-17T17:35:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.5
  - TASK-34
  - TASK-113
references:
  - decisions/webhooks.md
  - decisions/reliability.md
  - decisions/plugin-architecture.md
parent_task_id: TASK-37
priority: medium
ordinal: 549000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Version 2 of the inbox (TASK-168 research packet section 5, row 37.7, and Q5 step 8; decisions/reliability.md Queuing). Off the TASK-40 path. Carries the surviving intent of the old TASK-37.5 (multi-sink dispatch: the durable-enqueue target through the queue contract, never a bespoke queue) and its TASK-34 and TASK-113 dependencies.

Scope: once TASK-34 builds QueueService, the inline processor becomes an enqueue of the inbox item and the sweeper becomes the queue consumer plus a dead-letter queue that alerts. The inbox item remains the delivery log and the dedupe is unchanged. Consumers and handlers are still the ones registered through the webhooks hookspec, collected once at startup by the extension-point phase (TASK-113). The webhook inbox may itself be the durable cross-process reaction that justifies building TASK-34 (OQ19).

Out of scope: any change to protocols, content or the management plane.

Size: ~150 production LOC.
Production: prod (internal processing path).
Revert / blast radius: one revert restores inline processing plus the sweeper.
Change notice: none expected (no caller-visible change); confirm at planning.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The inline processor enqueues the inbox item through the QueueService contract and a consumer processes it; items past the retry cap go to the dead-letter queue and alert (test)
- [ ] #2 The inbox item remains the delivery log and delivery-id dedupe is unchanged (test)
- [ ] #3 No bespoke queue and no in-process event dispatcher is introduced (grep: no dispatch_background, register_handler or blinker in the capability)
- [ ] #4 Consumers and handlers are collected once at startup through the extension-point phase; no pluggy hook is called per request (test)
- [ ] #5 TASK-36 smoke tests pass; existing Slack-render webhooks are unaffected
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-30 hand-off from TASK-37.3 plan D13 (human-approved): the sensitive-kind rule (no body in the fallback, no consumers, envelope emptied once done) carries onto the queue.

2026-11-30 hand-off from TASK-37.3.1 (plan v2 R1-R5, human-approved): handler and consumer results (OperationResult) and the steps recorded on the item carry onto the queue.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-17T17:35:00Z

---

2026-12-17 (TASK-34 plan v2, D12): the inbox processor uses QueueService.send directly (the inbox item is the durable record, no outbox entry), with delay_seconds up to 900 for retry_at; longer delays stay on the item's retry_at and the sweeper. Consumers dedup on the delivery id, never the SQS MessageId.

---
<!-- COMMENTS:END -->
