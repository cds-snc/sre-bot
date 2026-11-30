---
id: TASK-200
title: >-
  Design session: timeline capture, durable and convergent (delivery,
  reconciliation, feedback, surfaces)
status: To Do
assignee: []
created_date: '2026-11-30T15:03:00Z'
labels:
  - incident
  - architecture
dependencies: []
references:
  - decisions/incident-management.md
  - decisions/reliability.md
priority: medium
ordinal: 560000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Human-led design session (architecture mode, no code), proposed at TASK-145.9.2 OQ9 and approved 2026-11-30. Input to TASK-147.1 (who may capture, whether the reaction stays the trigger) and done before the TASK-147.8 flip. TASK-145.9.2.3 keeps today's behaviour meanwhile.

Gap: no ADR says what capture does when the store, Slack or the report is down. Today the event is acknowledged before anything is durable; a reaction in any conversation the bot is in causes an incident lookup; redelivery and out-of-order add and remove are possible; one person's removal deletes a message another person also marked; success is silent and a failure is whispered once.

Direction to evaluate, not decided: level-triggered reconciliation (Slack holds the reactions; a leased job compares open incidents' reactions with the records and repairs both sides, events being wake-ups), against an inbox or queue (TASK-34, the webhooks inbox of decisions/webhooks.md). Evidence and sources: the 2026-11-30 comment on TASK-145.9.2.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Delivery and durability are decided (what survives a store, Slack or report outage and a crash), with the options compared against decisions/reliability.md and cited practice
- [ ] #2 Convergence is decided: redelivery, out-of-order add and remove, several people marking one message
- [ ] #3 Scope and cost are decided: which conversations cause work, which Slack calls and limits apply
- [ ] #4 User feedback, edits and deletions of a captured message, and the report as a projection of the records are decided
- [ ] #5 The other surfaces are covered: the API with no chat platform, and Teams (DRAFT-6 AC #3)
- [ ] #6 The decision is recorded in decisions/incident-management.md and implementation tasks are created or re-cut and placed in doc-11
<!-- AC:END -->
