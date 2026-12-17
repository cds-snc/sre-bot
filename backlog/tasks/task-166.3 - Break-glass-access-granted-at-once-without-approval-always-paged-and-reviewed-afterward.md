---
id: TASK-166.3
title: >-
  Break-glass access: granted at once without approval, always paged and
  reviewed afterward
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - access
  - security
dependencies:
  - TASK-166.2
parent_task_id: TASK-166
priority: medium
ordinal: 634000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). For an emergency, an eligible person activates a break-glass entitlement immediately; it is time-limited like any grant, pages SRE and the entitlement's owners when used, and opens a review that the owners must complete.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A break-glass activation grants access at once and pages SRE and the owners
- [ ] #2 Every activation opens a review that stays open until an owner completes it
<!-- AC:END -->
