---
id: TASK-218.2
title: Production declares security incidents in private channels
status: To Do
assignee: []
created_date: '2026-12-14T22:01:00Z'
updated_date: '2026-12-14T22:39:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-218.1
parent_task_id: TASK-218
ordinal: 608000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Set security_incident_conversation to private and admin_group_id in production.toml, with the user announcement. Waits on TASK-218.1 being deployed and on groups:history being added to the Slack app.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The Slack app has groups:history, groups:write and groups:read
- [ ] #2 production.toml sets security_incident_conversation to private and admin_group_id to the administrators' Slack user group
- [ ] #3 The PR carries the user announcement and the change notice
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-14 (human): admin_group_id is the @sre user group for now, to be replaced by a better named group later; a change is one line in production.toml.
<!-- SECTION:NOTES:END -->
