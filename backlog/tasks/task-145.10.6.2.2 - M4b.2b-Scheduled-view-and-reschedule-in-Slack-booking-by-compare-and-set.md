---
id: TASK-145.10.6.2.2
title: M4b.2b Scheduled view and reschedule in Slack, booking by compare-and-set
status: Done
assignee: []
created_date: '2026-12-09T20:56:00Z'
updated_date: '2026-12-15T20:57:00Z'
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
- [x] #1 An upcoming meeting opens the scheduled view from the command and both buttons; other states open the schedule view as before
- [x] #2 Reschedule is role-checked at press and on submission; refusals are private EN/FR lines naming the roles; a past picked time is a field error
- [x] #3 A reschedule shows its outcome and refreshes the scheduled view underneath; calendar-only invitees are named and the replace warning shown
- [x] #4 Booking writes the reference by compare-and-set; a lost guard deletes a new booking (idempotent, logged), re-reads and shows the current meeting, with no notice or event
- [x] #5 incident-management.md :34 and :83, reliability.md and people-and-accounts.md amended with Changes lines; doc-17 updated; ruff, mypy (no new errors in touched files), the four make checks and the full pytest pass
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

2026-12-10 (implemented in clone /home/vscode/clones/m4b2b-134218 above #1964, 67609f56):
- Booking (service/schedule.py): the reference is written by replace_reference expecting the meeting id read (none for a first booking). A conflict counts as lost only when a re-read shows the record naming another meeting (or none): a new booking is then deleted (idempotent; postmortem_meeting_superseded; a failed delete is postmortem_meeting_superseded_delete_failed at error with its id), a replay is left, and the meeting the record names is shown as ALREADY_SCHEDULED with no notice or event. A conflict with the reference unchanged (a legacy record not at end state) keeps today's rule: warn, the booking stands, the next schedule replays.
- service/meeting.py: prepare_reschedule (role check first, then meeting_state; pickers default as the schedule view's via schedule.default_pickers; calendar_only = event addresses none of the defaulted people's emails match, case-folded) and current_meeting (re-read after CHANGED).
- Views: build_scheduled_view (time, link, invitee addresses, Reschedule button, no submit), build_reschedule_view (own ids, no dispatch_action: optional datetimepicker, start-after, replace checkbox, prefilled pickers, calendar-only line), build_reschedule_outcome_view (moved, picked unchecked, notice not posted, not-invited role holders as mentions, no slot with result.not_moved, ended, missing, past time, CHANGED with result.changed). New EN/FR keys result.not_moved and result.changed.
- Handlers: _open_view opens the scheduled view for UPCOMING (an unreadable meeting opens the schedule view, postmortem_meeting_state_unreadable); handle_reschedule_press pushes the reschedule view or the refusal (roles named, ended, missing); handle_reschedule_submission answers a past picked time with response_action errors on the picker, else working view, reschedule, outcome on the pushed view, and refreshes the root view (root_view_id) with the moved meeting or, after CHANGED, the meeting as it now is; a failed refresh is postmortem_scheduled_view_not_refreshed.
- The locales test's sentence-literal check now skips async def docstrings too (it missed them).
- Size: ~476 net production code lines in 4 .py files (plan estimate ~290); raised for a ruling at hand-off.
- Open before merge: H35 (dev workspace: root view refreshed under the pushed view; a stale If-Match refused on events.patch). The task stays In Progress until the human confirms it.

2026-12-10 gates (clone, shared venv, uv run --no-sync): ruff check and ruff format --check clean; lint-imports 19 kept; settings-key-ownership, package-shape, test-seams, task-references OK; mypy 28 errors in 8 files (main's baseline, no touched file); full pytest 10040 passed (a first run failed two legacy-surface tests: the button press built the meeting scheduler for an incident with no meeting reference; fixed, the calendar is not touched without a reference).

2026-12-15 (H110 second run): the two-window part of H35 failed (both submissions rescheduled); fix tracked in TASK-145.10.6.2.3. The rest of H35 (the view underneath shows the new time) still to confirm by the human.

2026-12-15: dev-workspace checks confirmed by the human after #2014 (TASK-145.10.6.2.3) deployed: two-window reschedule (the second submission says the retro changed, the event moved once), stale cancel (says the retro changed, the meeting stays), the scheduled view underneath shows the new time, and a follow-up to a past retro shows 'The last retro took place …' with the past event kept.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Scheduled view and reschedule in Slack, booking by compare-and-set, merged in #1969. The H35 checks (view underneath shows the new time; two windows: the second submission refused, the event moved once) passed on the dev workspace 2026-12-15 once #2014 made reschedule act on the viewed version.
<!-- SECTION:FINAL_SUMMARY:END -->
