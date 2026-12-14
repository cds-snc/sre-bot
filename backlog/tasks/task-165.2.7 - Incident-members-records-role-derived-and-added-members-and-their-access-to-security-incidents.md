---
id: TASK-165.2.7
title: >-
  Incident members: records, role-derived and added members, and their access to
  security incidents
status: To Do
assignee: []
created_date: '2026-12-14T20:23:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.2.6
  - TASK-83.4
  - TASK-83.5
  - TASK-83.6
  - TASK-83.16
parent_task_id: TASK-165.2
ordinal: 606000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Last slice of TASK-165.2. Outline only: planned when people are populated.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A member is a person, from a role held or added by hand; an unlinked account is never granted access.
- [ ] #2 A member sees their security incident on every read path without incident.read_restricted; losing membership ends that on the next read.
- [ ] #3 Membership changes no IdP or platform group.
- [ ] #4 The read API returns the roles and members as person references.
<!-- AC:END -->
