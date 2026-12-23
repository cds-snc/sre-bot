---
id: TASK-165.1.4
title: Repository coverage report (deferred)
status: To Do
assignee: []
created_date: '2026-12-23T15:19:00Z'
updated_date: '2026-12-23T15:49:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.1.5
parent_task_id: TASK-165.1
priority: low
type: feature
ordinal: 668000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
A leased bot job lists the organisation's repositories and compares them with the catalogue, so that the gaps become visible and are cleaned up.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The job reports active repositories missing from the catalogue, owners that are not known groups, and entries whose repository was renamed, matched on the repository's numeric id
- [ ] #2 Results are grouped by owner group, emitted as a metric, and lead to a reminder path
- [ ] #3 Names of private repositories never reach a public place
- [ ] #4 The GitHub credential is the bot's own App with read access to repository metadata only; without it the job is not registered and the app boots
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Waits on the bot's own GitHub App (human step). TASK-230.2 reuses the repository listing. Does not hold up TASK-165.3.

2026-12-23 (human, scope ruling): deferred until Backstage is the source; the organisation's repositories are not scanned for now. The bot's GitHub App is not needed for the catalogue.
<!-- SECTION:NOTES:END -->
