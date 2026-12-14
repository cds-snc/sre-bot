---
id: TASK-165.2.2
title: >-
  Slack and AI incident reads go through the visibility policy; turning the
  security flag off needs a configured role
status: Done
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-14T21:54:00Z'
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
- [x] #1 Every Slack and AI read of an incident goes through the visibility policy, and a test fails when a new read path does not.
- [x] #2 Turning the security flag from yes to no needs one of the roles [incident_response] security_flag_change_roles names (default the incident commander), or the declarer when none is held; it is refused privately otherwise.
- [x] #3 Turning the flag on stays open to everyone who passes the command check; each change is logged with who made it.
- [x] #4 Whether a Slack command can be run in a channel its caller cannot see is confirmed in Slack's documentation before implementation.
- [x] #5 A user announcement and a change notice ship with the PR.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
From TASK-165.2 plan v2 (approved 2026-12-14, human).
1. Read paths: a command reads the incident of the conversation it is run in, through find_incident_for_conversation; the API reads through response/service/read.py. A source-scan test lists every use of a store method that returns incident data with the reason it is allowed, and fails on a new one.
2. Flag: [incident_response] security_flag_change_roles (default incident_commander, at least one, no repeats). update_fields checks it with check_incident_role only when the flag goes from yes to no, before the write. Refused privately in EN and FR, naming the configured roles. Each change is logged as incident_security_flag_changed with the person and the role used.
3. incident-coordination.md and incident-management.md updated; user announcement and change notice.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-14: implemented. AC #4: Slack's developer page says a command is typed in a conversation's message box and carries that conversation's channel_id, and its help says only a private channel's members can open it; no page states the combination in one sentence. A public channel is open to the whole workspace (TASK-218). Every Slack read starts from the conversation, so no read had to change; status-update buttons carry an id the bot wrote into a view opened there. Found: the incident list sheet shows security incidents' titles and channel links to whoever can open it (added to TASK-218). Limit: anyone in the conversation can assign roles, so the check stops mistakes, not a determined person. Gates: ruff and nine repository checks; mypy 28 errors in 8 untouched files (main's baseline); full pytest 10667 passed, 8 skipped.

2026-12-14 (#2004 review): the write that turns the flag off is conditional on the flag and the role holders the check read (IncidentStore.update_fields expected), so a role handed over or the flag turned on in between is a conflict.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Turning an incident's security flag off needs a configured role (default the incident commander), or the declarer when none is held; others are told privately in EN or FR, and each change is logged. A test fails when a new incident read bypasses the visibility rule.
<!-- SECTION:FINAL_SUMMARY:END -->
