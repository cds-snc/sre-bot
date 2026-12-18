---
id: TASK-165.2.7
title: >-
  Incident members: records, role-derived and added members, and their access to
  security incidents
status: To Do
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-18T15:30:00Z'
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

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-18 (TASK-165.2.6 plan, M1/M6): the members table is sre_bot_incident_members, PK = the incident id (the root's for a coordinated incident), SK = the person id, strings, no index, no TTL; the task role can already use it. Open for this task's plan, when TASK-83.16 merges:
(a) the five roles are stored on the incident as Slack user ids (features/incident/core/domain.py Incident role fields), while people-and-accounts.md says records naming a human store the person id: role-derived membership needs the roles as person ids or a resolution step;
(b) whether a membership check reads fresh on every use (incident-coordination.md: incident.read_restricted is privileged, membership re-checked on every use) or uses authorization.md's 15-minute verdict.
<!-- SECTION:NOTES:END -->
