---
id: TASK-165.2.3
title: Production roles that open the incident read API
status: To Do
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-14T20:52:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.2.1
  - TASK-218
  - TASK-131.2.2
parent_task_id: TASK-165.2
ordinal: 602000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Third slice of TASK-165.2, configuration only. Maps the named groups to incident.read and incident.read_restricted in production.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The security officer has answered who may read security incidents over the API.
- [ ] #2 The human has checked the members of both groups.
- [ ] #3 A valid Backstage token reaches the API in production and the edge checks pass (TASK-163).
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-14 (human): for now only the admins may read security incidents over the API, so incident.read_restricted maps to them. Still to name when this is planned: which group that is, and who gets incident.read.
<!-- SECTION:NOTES:END -->
