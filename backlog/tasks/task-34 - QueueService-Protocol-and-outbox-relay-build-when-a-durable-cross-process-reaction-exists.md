---
id: TASK-34
title: >-
  QueueService Protocol and outbox relay (build when a durable cross-process
  reaction exists)
status: In Progress
assignee: []
created_date: 2026-07-07 19:56
updated_date: '2026-12-18T16:27:00Z'
labels:
  - infrastructure
  - phase-4
  - reliability
milestone: m-4
dependencies:
  - TASK-5
  - TASK-106
  - TASK-109
references:
  - decisions/reliability.md
  - claude-research-outcome.md
  - https://github.com/cds-snc/sre-bot/issues/1288
  - decisions/plugin-architecture.md
priority: low
ordinal: 34000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Aligns with decisions/reliability.md (Queuing, Outbox) and claude-research-outcome.md: cross the cloud boundary only when a reaction must outlive a crash. Do NOT build speculatively - start this task when the first real consumer appears (e.g. the incident or webhooks migration needs durable work).

Steps when triggered:
1. QueueService Protocol (capability-shaped: send/receive/ack semantics, at-least-once, possibly out of order) + SQS implementation + in-memory fake.
2. Messages are control-plane signals: small, carrying correlation_id and intent; consumers re-fetch state from the store and authorize against the fetched entity; consumers idempotent via task-5 primitive.
3. Outbox table written in the same transaction as the state change; async relay; DLQ after bounded receives with alarm; DLQ replay is an authenticated operator action.
4. No "exactly-once" claims anywhere - at-least-once plus idempotent consumers.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 QueueService Protocol has an in-memory fake exercised by the integration suite
- [x] #2 Consumer template demonstrates: idempotency claim, state re-fetch, visibility-timeout extension honoring retry_after
- [x] #3 DLQ alarm exists; replay requires an authenticated principal
- [x] #4 grep: no exactly-once claims in code or docs
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 First real consumer migrated onto it as part of the same series
- [x] #2 PR references decisions/reliability.md
<!-- DOD:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, approved 2026-12-17 (human), after a program-scope assessment (all ADRs, doc-11, the open stack docs, large-scale-incident-analysis.md, the TASK-168 packet, prior tasks 83.2, 37.2.2, 64.2, 191.1, 207.3, upcoming 165.2.4/.5, 165.3, 60/61, 37.7, 179, and AWS and framework docs). Full decision record D1-D16 with sources: /workspace/tmp/task-34/decisions.md (rides into the ADRs through TASK-34.5).

D1 one SQS Standard work queue and Standard DLQ, not FIFO. D2 delete the idle legacy FIFO queues and sre_bot_sqs_access_role (H185: 0 sent/received/empty receives in 90 days; role never used). D3 SSE-SQS, retention 4 d source / 14 d DLQ, maxReceiveCount 5, redrive allow policy, visibility from [queue] (120 s), names sre-bot-work and sre-bot-work-dlq, URL resolved on first use; no queue resource policy, only the task role's IAM grants SQS (I4). D4 alarms: DLQ visible > 0 and source oldest-message age, to cloudwatch_warning; the outbox_entry_stale ERROR log event is caught by the existing SRE Bot Errors alarm (I1). D5 one shared sre_bot_outbox table, sparse GSI on pending_since, sent entries TTL 7 d; producers add Outbox.entry() to their write_atomically batch. D6 producer-supplied deterministic entry id written MustNotExist; consumers dedup on it, never the SQS MessageId. D7 best-effort flush after commit plus a Tier-2 leased sweeper (30 s, minimum age); no Streams. D8 in-process consumer, one long-poll loop per replica, lifespan host capability behind [queue] enabled (false until TASK-165.2.5); hand back unstarted messages on shutdown. D9 point-to-point: one handler per message type via register_queue_handlers; fan-out is one entry per target, wider than 100 via a batching handler; pub-sub only when a second independent consumer appears. D10 CloudEvents-shaped envelope (id, source, versioned type, subject, time, correlation_id), no entity data or secrets. D11 consumer template: claim, re-fetch, authorize, act, complete; retry_after sets visibility; the queue's dedup record TTL (15 d) outlives DLQ retention, checked at boot. D12 QueueService: send (delay <= 900), receive, delete, change_visibility; fake and one conformance suite. D13 DLQ replay through an authenticated, audited admin route calling StartMessageMoveTask. D14 no SQS emulator; fake in tests, moto for the adapter. D15 item 0's docs-cleanup patch rides with the dark PR. D16 external event ingress (TASK-179 EventBridge, webhooks OQ-R5) gets its own queue per source; the consumer host takes queue bindings.

Slices: TASK-34.1 contracts and fakes; TASK-34.2 terraform (own PR, production); TASK-34.3 SQS adapter, outbox store, settings; TASK-34.4 consumer host and relay; TASK-34.5 redrive route, grep check, ADR lines. 34.1, 34.3, 34.4, 34.5 ship as one dark PR with a size exception (fallback: 34.1+34.3, then 34.4+34.5). First consumer TASK-165.2.5 turns [queue] enabled on (DoD #1). Blast radius: 34.2 adds a queue, a table and alarms and deletes idle resources (one revert); the dark PR changes nothing while the queue is off.

TASK-34.2 implementation decisions I1-I6 approved 2026-12-17 (human); see TASK-34.2 notes. The SQS grants are a separate IAM policy because the shared task policy is near IAM's 6,144-character limit.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Dark PR (TASK-34.1, 34.3, 34.4, 34.5) built 2026-12-17. DoD #1 stays open: TASK-165.2.5 registers the first handler and sets [queue] enabled in production.

2026-12-18 (TASK-165.2.7 D7, human): TASK-165.2.5 is deferred with Backstage, so it is no longer the first consumer, and incident members need no queue (one conditional write per change). The first consumer is the first Slack-first one, named at TASK-165.3's planning; this task stays In Progress until it turns [queue] enabled on.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-07-28 13:20

---

Scope refinement from a 2026-07-28 architecture review: (1) Relay choice - prefer a POLLING relay (polling-publisher pattern) as the portable default for the outbox; treat DynamoDB Streams (transaction-log-tailing) as an AWS-only latency optimization behind the SAME relay Protocol, never leaking Streams into feature code. reliability.md updated to state this. (2) These three primitives are NOT interchangeable: the conditional-write store (TASK-58 / idempotency-coordination) gives mutual exclusion + dedup; QueueService gives durable at-least-once work; DynamoDB Streams only relays committed writes. QueueService sits BESIDE the conditional-write store, never replaces it. (3) Concrete triggers that make this non-speculative now: the notifications rebuild (TASK-32 - durable 'must deliver even if we crash' delivery is QueueService work, not a bespoke queue) and the retry-store consolidation (TASK-59, which depends on this task and folds app/infrastructure/resilience/retry/ onto QueueService). (4) Full-end-state mandate: ship the QueueService capability + SQS adapter + in-memory fake + DLQ/redrive as the single durable-queue owner; no bespoke per-feature durable queues survive alongside it.

---

created: 2026-07-28 14:34

---

2026-07-28 approvals architecture (decisions/approvals.md): the generic approval-workflow capability adds a third concrete, non-speculative consumer for this task. Its cross-package effect steps and the reclassified access/sync -> access/request advance (SYNC_COMPLETED/SYNC_FAILED, moved off the event bus per events.md) are durable workflow steps that ride the outbox/QueueService. TASK-61 (access/request refactor) depends on this; TASK-60 (approvals capability) designs its steps to hand off over this queue. Alongside notifications (TASK-32) and retry consolidation (TASK-59), the durable-work triggers now clearly exist.

---

created: 2026-09-24 20:10

---

2026-09-24 alignment with decisions/plugin-architecture.md and reliability.md: the queue (and publish-subscribe) Protocol is a core-service contract born in app/contracts/, implemented in app/infrastructure/queue/ with a transactional outbox, and resolved from the service registry (TASK-109). decisions/events.md is deleted and there is no in-process event bus; this contract is the only path for reactions that must reach every replica or survive a restart. First concrete consumer: the approvals continuation (TASK-61).

---

created: 2026-11-03T19:00:00Z

---

Coordination is the first durable cross-process consumer. When the E4 foundation is planned, split this task into atomic multi-item record write, queue infrastructure, and outbox write/relay slices, each within the PR size gate; coordination consumes the resulting idempotent event path.

---

created: 2026-11-25T20:53:00Z

---

2026-11-25 (TASK-168 re-cut, human-approved; packet OQ19): the webhook inbox (TASK-37.2.2: conditional-insert dedupe, item state machine, inline processing plus a lease-guarded sweeper) is a candidate first consumer, and may itself be the durable cross-process reaction that justifies building this task. TASK-37.7 moves the inbox onto QueueService once this lands and depends on it. No dependency change here.

---

created: 2026-12-07T18:38:00Z

---

2026-12-07 (TASK-145.12.3 plan v2, human-approved): once the outbox carries follower writes (the list projection among them), the daily incident list rebuild stays as the standing reconcile (workplace-systems.md rule 5); nothing of it is removed by this task.

---

created: 2026-12-08T18:53:00Z

---

2026-12-08 (TASK-191.1): an audit record follows its change's commit and a failed store write is only logged (observability.md Audit records). The outbox is the path to recording the change and its audit record as one write; include the audit record when the outbox lands.

---

created: 2026-12-09T15:30:00Z

---

TASK-207.3 (2026-12-09): the declare's later part (on-call lookup, report, video call, set-up, links, posts, on-call invite, list row) is a queue consumer waiting on this task; it stays in the Slack listener until then, and TASK-165.2 moves it onto the queue (decisions/incident-management.md Declare, 2026-12-09).

---
<!-- COMMENTS:END -->
