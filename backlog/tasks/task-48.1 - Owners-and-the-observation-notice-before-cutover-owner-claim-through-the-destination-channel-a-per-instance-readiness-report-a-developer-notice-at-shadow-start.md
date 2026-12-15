---
id: TASK-48.1
title: >-
  Owners and the observation notice before cutover: owner claim through the
  destination channel, a per-instance readiness report, a developer notice at
  shadow start
status: To Do
assignee: []
created_date: '2026-12-15T21:34:00Z'
updated_date: '2026-12-15T21:41:00Z'
labels:
  - webhooks
  - migration
milestone: m-4
dependencies:
  - TASK-37.4.2.2
  - TASK-131.2.2
  - TASK-37.4.4
  - TASK-37.6.1.2.2
parent_task_id: TASK-48
priority: high
ordinal: 615000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.7b (doc-11; approved 2026-12-15 by the human after a program-scope assessment, proposals v2, P3 and P4). TASK-48's phase 1 (inventory and owners, channel notices for unknown instances) moves ahead of the cutover, so owners know what will change and can say what they need before any instance moves. Upgraded records have no owner and are contacted through their destination channel (webhooks.md instance model); whoever answers confirms ownership (TASK-48 note, 2026-12-01). Until the Slack binding (TASK-37.6.2), SRE records the owner through WebhookAdmin on the team's answer, so no new code. The readiness report is a saved Logs Insights query over webhook_shadow_result and the captured items (TASK-37.4.4), per instance, shared privately with each owner; public text gives totals only. The developer notice at shadow start overrides the packet §7.4 matrix row for shadow (human, 2026-12-15). TASK-48 keeps phases 2-6.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Each upgraded instance's destination channel gets a claim message; the team that answers is recorded as owner through WebhookAdmin; unclaimed instances are listed with their claim date (review + report)
- [ ] #2 A readiness report per instance gives the protocols and kinds assigned, would-be refusals by reason and the fields the passthrough rule would drop, from the shadow results and captured items; each owner gets their own instances' report; public text gives totals only (review)
- [ ] #3 The developer notice, no action yet, goes out when shadow starts, per change-notice.md: what changes at cutover, how to see an instance's status, what to tell SRE, the constraints, the capture and the monitor window (review)
- [ ] #4 A quiet instance (no matched traffic) gets a dated channel notice before it moves (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15 (#2017 Copilot review, fixed): dependencies TASK-37.4.4 (the readiness report reads its captured items) and TASK-37.6.1.2.2 (the /api/v1/webhooks routes through which owners are recorded) added beside TASK-37.4.2.2 and TASK-131.2.2.
<!-- SECTION:NOTES:END -->
