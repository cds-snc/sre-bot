---
id: TASK-218.1
title: >-
  Security incidents can be declared with a private conversation (code, off by
  default)
status: Done
assignee: []
created_date: '2026-12-14T22:01:00Z'
updated_date: '2026-12-14T22:08:00Z'
labels:
  - incident
milestone: m-7
dependencies: []
parent_task_id: TASK-218
ordinal: 607000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The setting, the private channel at declare, the administrators' group, the announcement without details, and the reminder when the flag is turned on later. The default keeps channels public, so nothing changes until TASK-218.2.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 [incident_response] security_incident_conversation takes public or private, default public, and declare creates channels as today under the default
- [x] #2 Under private, an incident declared as a security incident gets a private channel; a public one is never created or reused in its place
- [x] #3 The declarer, security_group_id, admin_group_id and the people on call are invited; the announcement names only whom to ask
- [x] #4 Turning the security flag on under private posts a reminder in a channel that is still public
- [x] #5 Topic, purpose, canvas, bookmark, invite, post, join and archive work in a private channel, shown for the Slack adapter and the fake
<!-- AC:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
security_incident_conversation (default public) and admin_group_id in [incident_response]. Under private, a declared security incident gets a private channel, never replaced by a public one; its announcement names only whom to ask; turning the flag on later posts a reminder in a public channel. Full test suite 10729 passed, 8 skipped.
<!-- SECTION:FINAL_SUMMARY:END -->
