---
id: TASK-145.10.6.2.2
title: M4b.2b Scheduled view and reschedule in Slack, booking by compare-and-set
status: To Do
assignee: []
created_date: '2026-12-09T20:56:00Z'
updated_date: '2026-12-09T23:33:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.10.6.2.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.10.6.2
priority: medium
ordinal: 586000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M4b.2b (production), above M4b.2a. The command and the stale notice's buttons open the scheduled view for an upcoming meeting (time, link, invitees: a mention when the account is known, the address otherwise, private modal only; Reschedule; Close); other states keep the schedule view (M4b.3 changes ended and missing). Reschedule pushes its view after the role check (refusal pushes the error view naming the roles): optional datetimepicker, start-after days, a Replace the invitees checkbox over prefilled pickers, and a line naming calendar-only invitees that replacing removes; a past picked time is a field error; the submission shows the outcome and refreshes the root scheduled view. schedule.py writes the reference by replace_reference expecting what it read; a lost guard on a new booking deletes that event (idempotent, logged postmortem_meeting_superseded, a failed delete logged at error with its id), re-reads and shows the current meeting with no notice or event. ADR: incident-management.md :34 (roles by default, the setting) and :83 (scheduled view, reschedule rules), reliability.md compensation sentence, people-and-accounts.md display sentence. Before merge: dev-workspace check that the root view refreshes under the pushed view. Branch stack-m/task-145.10.6.2.2-reschedule-view.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 An upcoming meeting opens the scheduled view from the command and both buttons; other states open the schedule view as before
- [ ] #2 Reschedule is role-checked at press and on submission; refusals are private EN/FR lines naming the roles; a past picked time is a field error
- [ ] #3 A reschedule shows its outcome and refreshes the scheduled view underneath; calendar-only invitees are named and the replace warning shown
- [ ] #4 Booking writes the reference by compare-and-set; a lost guard deletes a new booking (idempotent, logged), re-reads and shows the current meeting, with no notice or event
- [ ] #5 incident-management.md :34 and :83, reliability.md and people-and-accounts.md amended with Changes lines; doc-17 updated; ruff, mypy (no new errors in touched files), the four make checks and the full pytest pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (human, M4b.2 plan, OQ-A..OQ-G as recommended). Production. ~290 production lines / 3 .py files plus ADRs.
1. service/schedule.py: _write_reference -> replace_reference(expected_vendor_id = the id read or None); on INCIDENT_RECORD_CONFLICT after a new (not replayed) booking, delete that event (410 success), log postmortem_meeting_superseded (a failed delete at error with the id), re-read the incident and return ALREADY_SCHEDULED with its current meeting; a replayed booking that loses only re-reads; no notice or event.
2. slack_views.py: build_scheduled_view, build_reschedule_view (own block and action ids, no dispatch_action; optional datetimepicker; start-after; Replace the invitees checkbox; prefilled pickers; calendar-only invitees line), build_reschedule_outcome_view; _names mentions known accounts, shows addresses otherwise (private modal only).
3. slack.py: _open_view reads meeting_state (UPCOMING -> scheduled view; others unchanged); handle_reschedule_press (role check; error view pushed or reschedule view pushed); handle_reschedule_submission (past time -> response_action errors; working view; reschedule; outcome; root view refreshed; crash -> error.failed); _refusal_key maps INCIDENT_ROLE_REQUIRED; register.
4. ADR: incident-management.md :34 and :83 with a Changes line; reliability.md compensation sentence (a side effect people can see, created before a guarded write that is lost, is undone by its idempotent inverse, logged, a failure logged at error; one people cannot see is logged by id, TASK-145.8.6); people-and-accounts.md display sentence (a person known only by an address is shown by it only in a view private to the viewer, never in a channel post); doc-17.
Tests: schedule_guard (new), schedule_views, schedule_entrypoints. Human before merge: dev-workspace check of the root view refresh. Merges alone in a quiet window; one revert; user announcement and change notice (meeting_change_roles, incident_retro_rescheduled).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09 (#1964 review): the reschedule service can answer RescheduleState.CHANGED (the meeting changed after it was read; nothing written): M4b.2b renders it in the outcome view with an EN/FR key telling the person the meeting changed meanwhile and offering the scheduled view again. Before merging, H35 also checks on the dev calendar that an events.patch with a stale If-Match is refused (412).
<!-- SECTION:NOTES:END -->
