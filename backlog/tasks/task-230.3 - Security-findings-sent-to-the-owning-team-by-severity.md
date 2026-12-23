---
id: TASK-230.3
title: Security findings sent to the owning team by severity
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
updated_date: '2026-12-23T15:50:00Z'
labels:
  - cloud
  - security
dependencies:
  - TASK-37.3
  - TASK-165.1.5
parent_task_id: TASK-230
priority: medium
ordinal: 642000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). Findings from Security Hub, GuardDuty, Microsoft Defender for Cloud and GitHub secret scanning arrive through the webhooks capability, are matched to the resource's owner through the catalogue, and become a notice, a tracked item or an incident by severity. notify_key_leak is this pattern for one case.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A finding reaches the resource owner's channel, and SRE when no owner is known
- [ ] #2 The severity-to-action mapping is configuration
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 (human, scope ruling): resource owners come with TASK-165.1.5; the bot's own catalogue holds on-call products only.
<!-- SECTION:NOTES:END -->
