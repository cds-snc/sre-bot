---
id: TASK-166.4
title: GitHub organisation teams and roles as an access platform adapter
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - access
  - github
dependencies: []
parent_task_id: TASK-166
priority: medium
ordinal: 635000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). A platform adapter in the access sync and grant paths for GitHub organisation team membership and roles, over the existing GitHub App client (app/integrations/github).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Team membership and roles can be granted and removed through the access workflow
- [ ] #2 The sync reports GitHub members whose access no grant or policy explains
<!-- AC:END -->
