---
id: TASK-227
title: >-
  Maintenance windows: alerts for a product during a declared window are
  recorded as notes, not posted or paged
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
updated_date: '2026-12-23T15:50:00Z'
labels:
  - webhooks
  - incident
  - alerts
dependencies:
  - TASK-226
  - TASK-165.1
priority: medium
ordinal: 629000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). A maintenance window is a managed record (product, start, end, reason, declared by) over the managed-content write path (TASK-178.2). While a window is active, alert conditions for that product are recorded and shown as notes in a digest instead of being posted to the alert channel or paging; an incident declared for the product during a window shows the window on its card. Products come from the catalogue (TASK-165.1). Bilingual through the translator.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 During an active window, alerts for the window's product are recorded as notes and neither posted nor paged
- [ ] #2 Alerts for other products, and alerts after the window ends, behave as before
- [ ] #3 An incident for a product under an active window shows the window
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 (human, scope ruling): until TASK-165.1.5, the catalogue lists on-call products only, so this works for those products.
<!-- SECTION:NOTES:END -->
