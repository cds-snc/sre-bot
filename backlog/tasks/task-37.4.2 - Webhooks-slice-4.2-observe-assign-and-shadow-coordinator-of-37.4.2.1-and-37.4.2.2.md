---
id: TASK-37.4.2
title: >-
  Webhooks slice 4.2: observe, assign and shadow (coordinator of 37.4.2.1 and
  37.4.2.2)
status: To Do
assignee: []
created_date: '2026-11-25T20:48:00Z'
updated_date: '2026-12-01T15:42:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.1
  - TASK-37.2.4
  - TASK-198
references:
  - decisions/webhooks.md
  - decisions/migration.md
parent_task_id: TASK-37.4
priority: high
ordinal: 544000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Coordinator (split 2026-12-01, human-approved). Do not write production code against this task.

- TASK-37.4.2.1: record what each instance receives.
- TASK-37.4.2.2: assign protocol and kinds from those observations, then the shadow run behind a per-instance flag.

Original scope and ACs: TASK-37.4.2.2. The notes below apply to both children.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 TASK-37.4.2.1 and TASK-37.4.2.2 are Done
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-27 (TASK-37.2.2 planning, human-approved): mounting the route needs the inbox table (TASK-37.2.4, row 22.3a) and the received-bytes body cap with a ceiling above the SNS cap (TASK-198, row 22.3b), both merged first.

2026-11-27 (TASK-37.2.2 implementation): the router is capabilities/webhooks/entrypoints/http.py (router, get_ingress), built and tested but not included; include it through register_routes here. Each new-path delivery logs webhook_received with the instance_ref and the passthrough-hardening fingerprint (field names only), which AC #4 can aggregate.

2026-11-30 hand-off from TASK-37.3 (plan v2, human-approved): the reviewed differences start from that plan's section 5; a sensitive kind's shadow result holds digests only and runs no handler.

2026-11-30 hand-off from TASK-37.3.1 (plan v2 R1-R5, human-approved): the reviewed differences gain the leak kind's broader match (the gcntfy- prefix) and its not-found wording (Notify answers 200 for any lookup failure, so never 'already revoked').

2026-12-01 (TASK-37.4.1 evidence, human-approved): shadow is where the missing evidence is learned. Senders are largely unidentifiable and the webhook_invocation log holds no Content-Type and no topic. The legacy route accepts bodies sent as text/plain (Upptime's Slack provider sets no Content-Type, so probably does this), while [webhooks] legacy_slack_json_content_types accepts only application/json and answers 415. The shadow must see such differences before cutover. Topics learned here fill the unset topic_arns (through TASK-37.6.1); instances seen with both protocols (7 in the export) are confirmed or reclassified from this traffic.
<!-- SECTION:NOTES:END -->
