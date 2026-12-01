---
id: TASK-37.4.2.1
title: 'Webhooks slice 4.2.1: record what each instance receives (prod, inert)'
status: To Do
assignee: []
created_date: '2026-12-01T15:42:00Z'
updated_date: '2026-12-01T17:22:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.1.1
references:
  - decisions/webhooks.md
parent_task_id: TASK-37.4.2
priority: high
ordinal: 563000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The observe step (created 2026-12-01, human-approved; decisions/webhooks.md section 10). Senders are mostly unidentifiable, so the protocol is learned from traffic, never from a file. On each delivery the route records on the instance's record, keyed by instance_ref and only when new, what it saw: SNS or Slack-shaped JSON, a plain-text body, the Content-Type and, for SNS, the topic. Covers records with no protocol, quiet and new ones included. Out of scope: assigning anything (TASK-37.4.2.2). An observation that fails never blocks or delays a delivery. Placement (legacy route or the capability's own) is decided at planning. Transitional writes outside WebhookAdmin; TASK-37.5 removes them.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A delivery records its observed protocol, media type, plain-text shape and SNS topic on the instance's record once, and a repeat writes nothing (test)
- [ ] #2 An observation failure is logged and the delivery is answered as today (test)
- [ ] #3 No payload value, URL token or sender address is recorded or logged (test)
- [ ] #4 The TASK-36.2 pins pass unchanged (test)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-01 (TASK-37.4.1.1, human-approved): the observation writes by the record's own key, which the route holds, so it also works on a record without the upgraded shape.
<!-- SECTION:NOTES:END -->
