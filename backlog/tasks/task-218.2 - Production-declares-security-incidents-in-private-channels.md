---
id: TASK-218.2
title: Production declares security incidents in private channels
status: Done
assignee: []
created_date: '2026-12-14T22:01:00Z'
updated_date: '2026-12-15T15:29:00Z'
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
- [x] #1 The Slack app has groups:history, groups:write and groups:read
- [x] #2 production.toml sets security_incident_conversation to private and admin_group_id to the administrators' Slack user group
- [x] #3 The PR carries the user announcement and the change notice
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-14 (human): admin_group_id is the @sre user group for now, to be replaced by a better named group later; a change is one line in production.toml.

2026-12-14: production.toml sets the private conversation and the administrators' group (id given by the human). Opened as a draft on top of TASK-218.1's PR. It merges only once TASK-218.1 is deployed and groups:history is added and the app reinstalled (AC #1). The announcement and the change notice are in the PR description.

2026-12-15 (human, H103): groups:history added and the Slack app reinstalled; #2008 merged and deployed (5bfd642f). Closed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Production declares security incidents in private channels: production.toml sets security_incident_conversation = private and admin_group_id (#2008, deployed 5bfd642f); the Slack app holds groups:history, groups:write and groups:read (H103).
<!-- SECTION:FINAL_SUMMARY:END -->
