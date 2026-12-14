---
id: TASK-165.2.5
title: POST /api/v1/incidents declares an incident
status: To Do
assignee: []
created_date: '2026-12-14T20:23:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.2.4
  - TASK-34
  - TASK-83.16
parent_task_id: TASK-165.2
ordinal: 604000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Fifth slice of TASK-165.2 (its ACs #11 and #12). Outline only: planned when its blockers are merged.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The route declares through incident.response's declare service, with permission incident.declare and the declarer a person reference; a replay returns the stored incident.
- [ ] #2 A severity outside [incident_core] offered_severities is refused with a 422 when the request arrives; a replay is not re-checked.
- [ ] #3 The declare's later part runs on the queue.
<!-- AC:END -->
