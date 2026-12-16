---
id: TASK-166.6
title: SCIM adapter for SaaS platforms that support it
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - access
dependencies: []
parent_task_id: TASK-166
priority: low
ordinal: 637000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). One generic SCIM 2.0 platform adapter so a SaaS application that supports SCIM joins the access workflow by configuration (endpoint, credential reference, group mapping), not code.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A SaaS platform with SCIM is added by configuration and its group membership is granted and removed through the access workflow
<!-- AC:END -->
