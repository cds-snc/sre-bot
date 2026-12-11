---
id: TASK-37.6.1.3
title: Create pipeline-served instances and change destinations (developer notice)
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-11T14:33:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.6.1.2
  - TASK-37.4.3
parent_task_id: TASK-37.6.1
priority: high
ordinal: 574000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 3 of TASK-37.6.1 (plan v2 R2, human-approved 2026-12-07), row 22.8b, after the cutover (TASK-37.4.3).

Scope:
- POST create: only protocols the pipeline verifies (aws_sns now; standard_webhooks from TASK-47); aws_sns requires topic_arns; owner required; destinations validated against ConfiguredSystems; stamps record_version and revision 1; the instance is served by the pipeline from birth; the URL is returned once.
- PATCH destinations, for pipeline-served instances only.
- security.md Migration reworded: the control plane issues only instances verified from their first delivery; the legacy Slack create keeps issuing within the risk-accepted population until TASK-37.6.2.

Production: prod. Revert: one revert. Change notice: developer notice.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Create refuses a protocol the pipeline does not verify, an aws_sns instance without topic_arns and a missing owner (tests)
- [ ] #2 A created instance is served by the pipeline on its first delivery and its URL is returned only in the create response (tests)
- [ ] #3 Destination changes are validated against ConfiguredSystems and refused for a legacy-served instance (tests)
- [ ] #4 security.md Migration wording is updated (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10 (INF-039, TASK-210 plan v2, human-approved): an update cannot clear topic_arns on an aws_sns instance (as create already requires it); each entry's account must be in [webhooks] sns_sender_accounts.

2026-12-11 (TASK-210.2 plan v2, human-approved): the write-time check that each topic_arns entry's account is listed reads the effective list (configured accounts plus the organisation's account groups, TASK-210.2.2), through the same injected view as the floor. An owner cannot name a topic in an account outside it; adding an account is a configuration pull request.
2026-12-11 (TASK-37.6.4): CREATE_ACTION webhooks.instance.create is in capabilities/webhooks/domain/admin.py beside ENABLE_ACTION and DISABLE_ACTION; WebhookAdmin's create records under it.
<!-- SECTION:NOTES:END -->
