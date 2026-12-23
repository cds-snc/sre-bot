---
id: TASK-228
title: >-
  Change events: deploys and other changes linked to the incidents of the
  product they touched
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
updated_date: '2026-12-23T15:50:00Z'
labels:
  - webhooks
  - incident
dependencies:
  - TASK-37.3
  - TASK-165.1.5
priority: medium
ordinal: 630000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). Add a change event kind to the webhooks capability, fed by GitHub deployment and release events and by our own deploys (the /version merge SHA), each mapped to a product through the catalogue (TASK-165.1). An incident's record lists the changes to its product in a configurable look-back period, so responders see what changed before the incident; the same list feeds the investigation context (TASK-179).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 GitHub deployment events and the bot's own deploys are stored as change events mapped to a product
- [ ] #2 An incident shows the changes to its product within the configured look-back period
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 (human, scope ruling): mapping a repository's deployment to its product needs repositories, which come with TASK-165.1.5; the bot's own catalogue holds on-call products only.
<!-- SECTION:NOTES:END -->
