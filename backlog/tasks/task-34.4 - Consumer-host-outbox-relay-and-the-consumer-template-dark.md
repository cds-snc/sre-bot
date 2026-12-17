---
id: TASK-34.4
title: Consumer host, outbox relay and the consumer template (dark)
status: To Do
assignee: []
created_date: '2026-12-17T17:34:00Z'
updated_date: '2026-12-17T17:35:00Z'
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
- [ ] #1 A message sent twice runs its handler once (asserted through the claim, not timing)
- [ ] #2 A TRANSIENT_ERROR with retry_after sets the message's visibility to it and leaves it on the queue
- [ ] #3 An entry missed by the flush is sent by the sweeper after the minimum age; a stale entry logs outbox_entry_stale once
- [ ] #4 With [queue] enabled false nothing polls; shutdown hands back received but unstarted messages
- [ ] #5 An unknown message type is not deleted and is logged
<!-- AC:END -->
