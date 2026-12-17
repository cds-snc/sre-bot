---
id: TASK-34.4
title: Consumer host, outbox relay and the consumer template (dark)
status: Done
assignee: []
created_date: '2026-12-17T17:34:00Z'
updated_date: '2026-12-17T19:18:00Z'
labels:
  - infrastructure
  - reliability
dependencies:
  - TASK-34.3
references:
  - decisions/reliability.md
  - decisions/lifecycle.md
parent_task_id: TASK-34
priority: high
ordinal: 649000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-34 D7, D8, D9, D11, D16: the consumer host started by the lifespan beside the scheduler, behind [queue] enabled (false in base and production), one long-poll loop per replica over a list of queue bindings (the work queue only for now), dispatch by type to the one registered handler, shutdown that stops receiving, finishes in-flight handlers within the lifespan budget and hands back unstarted messages; the relay: Outbox.flush after commit and a Tier-2 leased sweeper with a minimum age, logging outbox_entry_stale once per stale entry; the consumer template: claim on feature:intent:message id with the queue's dedup TTL, re-fetch, authorize, act, complete, retry_after sets visibility, a raise releases.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A message sent twice runs its handler once (asserted through the claim, not timing)
- [x] #2 A TRANSIENT_ERROR with retry_after sets the message's visibility to it and leaves it on the queue
- [x] #3 An entry missed by the flush is sent by the sweeper after the minimum age; a stale entry logs outbox_entry_stale once
- [x] #4 With [queue] enabled false nothing polls; shutdown hands back received but unstarted messages
- [x] #5 An unknown message type is not deleted and is logged
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Verified: tests/unit/infrastructure/queue/test_queue_consumer_dispatch.py (a message sent twice runs once through the claim; retry_after holds the message that long; a raise, a permanent error or a transient error without a hint release the claim and the message returns; an unknown type is left and logged queue_message_unreadable; a message claimed elsewhere is left), test_queue_consumer_shutdown.py (received-but-unstarted messages are handed back with visibility 0; an in-flight handler finishes and its message is deleted; past the budget it is cancelled and its claim released), test_queue_relay_sweep.py (the sweeper leaves entries younger than the minimum age, sends missed ones, logs outbox_entry_stale once at error), tests/unit/server/test_server_queue_host_start.py (with [queue] enabled false nothing polls and no relay job registers), test_queue_consumer_template.py (the consumer template). Decision taken while implementing: any returned error, permanent included, releases the claim so a failing message ends in the DLQ; this differs from the 2026-12-15 rule for Slack confirmations, written as such in reliability.md. The skip event is DEBUG (the boot INFO budget).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The in-process consumer host (lifespan, after the scheduler, behind [queue] enabled), the outbox relay sweeper as a leased job, outbox_entry_stale, and the consumer template.
<!-- SECTION:FINAL_SUMMARY:END -->
