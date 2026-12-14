---
id: TASK-165.2.2
title: >-
  Slack and AI incident reads go through the visibility policy; turning the
  security flag off needs a configured role
status: To Do
assignee: []
created_date: '2026-12-14T20:23:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.2.1
parent_task_id: TASK-165.2
ordinal: 601000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Second slice of TASK-165.2. A command run in the incident's own conversation may read that incident; every other read goes through can_view.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Every Slack and AI read of an incident goes through the visibility policy, and a test fails when a new read path does not.
- [ ] #2 Turning the security flag from yes to no needs one of the roles [incident_response] security_flag_change_roles names (default the incident commander), or the declarer when none is held; it is refused privately otherwise.
- [ ] #3 Turning the flag on stays open to everyone who passes the command check; each change is logged with who made it.
- [ ] #4 Whether a Slack command can be run in a channel its caller cannot see is confirmed in Slack's documentation before implementation.
- [ ] #5 A user announcement and a change notice ship with the PR.
<!-- AC:END -->
