---
id: TASK-165.1.5
title: Backstage adapter for the product catalogue (deferred)
status: To Do
assignee: []
created_date: '2026-12-23T15:19:00Z'
updated_date: '2026-12-23T15:50:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.1.1
parent_task_id: TASK-165.1
priority: low
type: feature
ordinal: 669000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
An optional adapter that serves the ProductCatalog contract from Backstage where an instance configures it. Deferred: Backstage is not a dependency of incident work. Entity references are the same in both sources, so stored incidents need no migration.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 With Backstage configured, ProductCatalog serves the same contract from it; without it the default adapter is used
- [ ] #2 Every entity reference stored on an incident resolves in Backstage before the switch
- [ ] #3 Repositories of a product, the product and owner of a repository, and teams are read from Backstage
- [ ] #4 On-call schedules and contacts stay in the bot's private content, joined to the Backstage entity by its reference, and are never written to Backstage or a public repository
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 (human, scope ruling, TASK-165.1.1 plan v2 S2): AC #2 replaced; repositories, owner lookup and teams move here. Reads use by-refs and by-query with a token limited to the catalogue plugin; GET /entities is deprecated.
<!-- SECTION:NOTES:END -->
