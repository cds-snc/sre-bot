---
id: TASK-230.1
title: >-
  Azure management groups and subscriptions in the cloud_accounts capability
  (read-only)
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - cloud
  - azure
dependencies: []
parent_task_id: TASK-230
priority: low
ordinal: 640000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). An Azure adapter in app/capabilities/cloud_accounts next to aws_organizations: management groups as account groups, subscriptions as accounts. Read-only.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 cloud_accounts lists Azure management groups and subscriptions through the same port as AWS
- [ ] #2 The adapter makes no write call
<!-- AC:END -->
