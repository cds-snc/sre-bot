---
id: TASK-230.2
title: GitHub repositories as cloud resources tied to their owners
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - cloud
  - github
dependencies: []
parent_task_id: TASK-230
priority: low
ordinal: 641000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). Repositories of the GitHub organisation become resources in the inventory, each tied to its owner from the catalogue (the repositories' catalog-info.yml through Backstage where configured).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The inventory lists the organisation's repositories with their owner, or flags those without one
<!-- AC:END -->
