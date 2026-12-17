---
id: TASK-221.4.3
title: Production role grants oncall.rotation.manage to the SRE group for API callers
status: To Do
assignee: []
created_date: '2026-12-17T16:20:00Z'
labels:
  - oncall
  - authorization
dependencies:
  - TASK-221.4.2
  - TASK-131.2.2
references:
  - decisions/authorization.md
  - decisions/oncall.md
parent_task_id: TASK-221.4
ordinal: 645000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. TASK-221.4.2 ships /api/v1/oncall rotation routes behind oncall.rotation.manage with no production role: authorization.md allows no production role with groups until TASK-131.2.2 lands the first one (webhooks_admin). In production the routes answer 403 and Slack works by self-service (the shift's member, the substitute, the person away). WHAT. Once TASK-131.2.2 has merged, add an [authorization.roles] entry in production.toml granting oncall.rotation.manage to the SRE group, following that task's pattern and gates. A Slack caller has no email, so the grant does not reach Slack; SRE admins swapping others' shifts from Slack wait for TASK-83's people resolution (noted on TASK-83.11).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 production.toml grants oncall.rotation.manage to the SRE group through the role pattern TASK-131.2.2 established
- [ ] #2 An API caller in the group swaps another member's shift (200) and a caller outside it gets 403, checked after deploy
<!-- AC:END -->
