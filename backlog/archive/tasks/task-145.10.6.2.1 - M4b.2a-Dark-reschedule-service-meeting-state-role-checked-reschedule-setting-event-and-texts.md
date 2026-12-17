---
id: TASK-145.10.6.2.1
title: >-
  M4b.2a Dark reschedule service: meeting state, role-checked reschedule,
  setting, event and texts
status: Done
assignee: []
created_date: '2026-12-09T20:56:00Z'
updated_date: '2026-12-09T23:33:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.10.6.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.10.6.2
priority: medium
ordinal: 585000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M4b.2a (dark), above #1962 (M4b.1). The scheduled view and reschedule service without a caller: postmortem/service/meeting.py meeting_state (none, upcoming, ended, missing; derived from the event, never stored; read by TASK-192) and reschedule (role-checked with the typed [incident_postmortem] meeting_change_roles setting before any calendar call; ended and missing never patched; next free slot with every current role holder required and the event's other invitees invited, or a picked future time unchecked; time-only patch unless the invitees are replaced; channel notice; incident_retro_rescheduled log event with previous_start and start). Attendee.account_id becomes optional for invitees known only by the calendar. EN/FR keys for M4b.2b's views. TODO(TASK-122) lines repointed to TASK-191. The implementation-planning skill records the dark/production split rule. Branch stack-m/task-145.10.6.2.1-reschedule-service.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 meeting_state derives none, upcoming (in progress included), ended at end <= now and missing from the event; a failed read is returned classified; nothing is stored
- [x] #2 reschedule is role-checked with meeting_change_roles before any calendar call; ended, missing and a past picked time are outcomes, never patched
- [x] #3 reschedule patches the same event: the next free slot (every current role holder required, other invitees invited, the current start excluded, role holders not invited named) or a picked time; attendees sent only when replaced; then the notice and incident_retro_rescheduled with previous_start and start
- [x] #4 meeting_change_roles is typed, defaults to IC, OL and PO, refuses an empty or repeated list and is mirrored in base.toml; the EN/FR keys have parity; both TODO(TASK-122) lines read TODO(TASK-191)
- [x] #5 implementation-planning skill and doc-17 updated; ruff, mypy (no new errors in touched files), the four make checks and the full pytest pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (human, M4b.2 plan with the program-scope assessment, OQ-A..OQ-G as recommended). Dark: no caller. ~285 production lines / 7 .py files.
1. postmortem/settings.py: meeting_change_roles tuple[IncidentRole, ...] (default incident_commander, operations_lead, postmortem_owner; empty or repeated refused); base.toml mirror under [incident_postmortem].
2. interfaces.py: MeetingRescheduledEvent (incident, conversation, user, meeting, previous_start, start, at); PostmortemEventSink.send_meeting_rescheduled; ScheduleTexts.rescheduled_notice(meeting, *, picked).
3. adapters/sentinel.py incident_retro_rescheduled; the in-memory sink records it; TODO(TASK-122) -> TODO(TASK-191) in sentinel.py and providers.py.
4. domain.py: Attendee.account_id str | None (None: an invitee known only by the calendar; transient, never stored; people-and-accounts.md :14).
5. service/meeting.py (new): MeetingState none/upcoming/ended/missing and meeting_state (derived; end <= now is ended, in progress is upcoming; a get failure classified). reschedule: find the incident, check_incident_role with the roles before any calendar call, meeting_state (ended and missing are outcomes, never patched), a picked start at or before now is PAST_TIME and a picked slot is unchecked; otherwise every current role holder must attend (OQ-C), the event other invitees are invited, role holders not on the event are named, or the replaced lists; holidays per the setting, one busy read, find_slot over candidates without the current start; patch time only (attendees only when replaced); notice when writable; incident_retro_rescheduled.
6. texts.py and EN/FR locales: rescheduled_notice and the keys M4b.2b views use; error.role_required with {roles}; role.<value> names.
7. implementation-planning skill: the 2026-11-16 split rule; doc-17 row.
Tests: meeting_state, reschedule_service, settings_load, sentinel_sink, locales, schedule_views (Attendee without an account).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09: implemented test-first above #1962 (3f5276ea). AC #1: test_incident_postmortem_meeting_state.py (none without a calendar call; later, in progress, ends now, yesterday; missing; a failed read classified). AC #2-#3: test_incident_postmortem_reschedule_service.py (22 tests: role refusal before any calendar call with the calendar failing; roles from the setting; the declarer when none is held; ended, missing, no reference, past picked time never patched; picked time unchecked with no availability read; every role holder required and the operations lead named not_invited; a calendar-only invitee invited, never required; the current start excluded; replaced list sent whole; no attendees; holiday refuse and proceed; patch failure and NOT_FOUND; one notice and one event; archived channel). AC #4: settings_load (default, empty, repeated, unknown refused, base.toml mirror), locales parity and the three new capped labels, sentinel_sink incident_retro_rescheduled, both TODO lines read TODO(TASK-191). Deviation from the plan outline: ScheduleTexts.rescheduled_notice takes the meeting only (the channel notice reads the same for a picked time; the outcome view says it was not checked). schedule.py: role_holders, read_attendees, read_holidays, read_busy, post_notice and as_failure made public and shared (behaviour unchanged); slack_views._names names a calendar-only attendee by address. Gates: ruff clean; lint-imports 19 kept; settings ownership, package shape, test seams, task references, fake coverage OK; mypy 28 errors in 8 files (main baseline), none in a touched file.

Full pytest (clone, shared venv, under the lock): 9815 passed.

Review fix 2026-12-09 (#1964 Copilot thread, TDD; restacked onto #1962's review fixes): two reschedules at once no longer both succeed. ScheduledMeeting carries the vendor's version (Calendar's etag) and MeetingScheduler.patch takes if_version: the Google adapter sends it as If-Match and maps Calendar's 412 to PERMANENT_ERROR WRITE_CONFLICT, the fake keeps a version per change and refuses a stale one (parity suite on both). reschedule patches at the version it read and answers the new RescheduleState.CHANGED with nothing patched, posted or sent when the meeting changed meanwhile (another reschedule or a hand edit). M4b.1's compare-and-set does not cover this: a reschedule keeps the event id, so the stored reference does not change. This closes the M4b.2 OQ-G deferral in this dark layer (OQ-G had kept it out of the production layer); patch's num_retries=0 stays for TASK-87.1. Google documents If-Match and 412 conditionNotMet for update and delete (version-resources guide, errors guide) but not for events.patch by name: H35 on the dev calendar confirms a stale If-Match patch is refused before M4b.2b merges; were patch to ignore it, behaviour is today's (last write wins). outbound-clients.md updated. Gates: ruff; incident unit tests 3576 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Dark reschedule service for the postmortem meeting: meeting_state (none, upcoming, ended, missing; derived, never stored) and a role-checked reschedule that moves the same event to the next free time (every role holder required, calendar-only invitees invited, the current time excluded) or a picked future time, time-only unless the invitees are replaced, with one notice and incident_retro_rescheduled. Typed [incident_postmortem] meeting_change_roles (default IC, OL, PO); Attendee.account_id optional for calendar-only invitees; EN/FR keys for M4b.2b; TODO(TASK-191); implementation-planning split rule. No caller yet (M4b.2b).
<!-- SECTION:FINAL_SUMMARY:END -->
