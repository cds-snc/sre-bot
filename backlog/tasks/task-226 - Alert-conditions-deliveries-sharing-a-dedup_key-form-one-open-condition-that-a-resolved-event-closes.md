---
id: TASK-226
title: >-
  Alert conditions: deliveries sharing a dedup_key form one open condition that
  a resolved event closes
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - webhooks
  - alerts
dependencies:
  - TASK-37.3
priority: medium
ordinal: 628000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). Webhooks event model already carries dedup_key (decisions/webhooks.md, TASK-37.2.1), but nothing keeps an open condition. Add it: the first alert event for a key opens a condition and posts once; later deliveries with the same key update that post and the condition's count instead of posting again; a resolved event with the same key closes it. Conditions are records with an expiry so abandoned ones do not stay open. Lane B (webhooks) work: placed after the holiday pause (no webhooks production change 2026-12-18 to 2027-01-11).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Deliveries with the same dedup_key while a condition is open update one post and its count, not new posts
- [ ] #2 A resolved event with the same dedup_key closes the condition and marks the post resolved
- [ ] #3 An open condition with no new delivery expires after a configurable period
<!-- AC:END -->
