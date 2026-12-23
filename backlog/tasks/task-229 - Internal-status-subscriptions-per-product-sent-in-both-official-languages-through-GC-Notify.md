---
id: TASK-229
title: >-
  Internal status subscriptions per product, sent in both official languages
  through GC Notify
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
updated_date: '2026-12-23T15:50:00Z'
labels:
  - incident
  - comms
dependencies:
  - TASK-165.1
priority: low
ordinal: 631000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). People subscribe to a product's internal status; when an incident affecting that product posts a status update, subscribers get it by email through GC Notify, in the languages the deployment's language policy sets (decisions/languages.md). Products come from the catalogue (TASK-165.1); updates are the comms subdomain's approved status updates.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A person can subscribe to and unsubscribe from a product's internal status
- [ ] #2 An approved status update for an incident affecting the product reaches its subscribers in the configured languages
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 (human, scope ruling): until TASK-165.1.5, the catalogue lists on-call products only, so this works for those products.
<!-- SECTION:NOTES:END -->
