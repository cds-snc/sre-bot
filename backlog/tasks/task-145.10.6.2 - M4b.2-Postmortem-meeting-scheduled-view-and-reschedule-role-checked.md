---
id: TASK-145.10.6.2
title: 'M4b.2 Postmortem meeting: scheduled view and reschedule, role-checked'
status: To Do
assignee: []
created_date: '2026-12-09T19:03:00Z'
updated_date: '2026-12-09T19:03:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.10.6.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.10.6
priority: medium
ordinal: 583000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M4b.2 (production), plan v2 approved 2026-12-09 (TASK-145.10.6 comment). The command and the stale notice's button show an upcoming meeting in the scheduled view (time in the viewer's language, link, invitees; Reschedule; the modal's Close) instead of the schedule view; meeting state none/upcoming/ended/missing is derived from the event (postmortem/service/meeting.py meeting_state, also read by TASK-192). Reschedule checks check_incident_role with the typed [incident_postmortem] meeting_change_roles setting (default incident_commander, operations_lead, postmortem_owner) when its view opens and on submission, refusing privately with EN/FR error.role_required; it re-reads the event (an ended meeting is refused with error.meeting_ended and never patched), then patches the same event with sendUpdates=all: the next free slot (role holders must attend, the event's other invitees invited) or a picked date and time (no calendar check, said in the outcome); invitees are kept unless the person fills the replace-invitees pickers. Channel notice in the shared languages; incident_retro_rescheduled log event (with previous_start). Booking writes its reference by replace_reference expecting what it read. The postmortem TODO(TASK-122) lines become TODO(TASK-191). incident-management.md Postmortem availability paragraph amended. Branch stack-m/task-145.10.6.2-meeting-reschedule.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 An upcoming meeting opens the scheduled view from the command and the button; state is derived from the event, never stored
- [ ] #2 Reschedule is role-checked at open and submission with meeting_change_roles; refusals are private EN/FR lines; an ended or missing meeting is never patched
- [ ] #3 Reschedule patches the same event: next free slot or a picked future time; invitees unchanged unless replaced; notice, incident_retro_rescheduled event
- [ ] #4 Booking writes the reference by compare-and-set; a lost guard re-reads and shows the current meeting
- [ ] #5 incident-management.md Postmortem paragraph amended; doc-17 updated; ruff, mypy (no new errors in touched files), the four make checks and the full pytest pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (plan v2; TASK-145.10.6 comment), outline; steps refined at pickup against the merged M4b.1. ~360 production lines / 9 files. 1 settings + base.toml meeting_change_roles. 2 interfaces: MeetingRescheduledEvent, send_meeting_rescheduled, ScheduleTexts.rescheduled_notice; adapters/sentinel.py incident_retro_rescheduled; TODO(TASK-122) -> TODO(TASK-191) in providers.py and sentinel.py; fakes. 3 service/meeting.py meeting_state and reschedule (role check, re-read, search or picked time, patch with attendees only when replaced, notice, event); schedule.py writes the reference by replace_reference expecting what it read, a lost guard re-reads and shows the meeting. 4 slack_views.py scheduled and reschedule views; slack.py open reads meeting_state, Reschedule pushes its view, submission, refusal mapping. 5 texts and EN/FR locales. 6 incident-management.md Postmortem availability paragraph and Changes line; doc-17. Tests: meeting_state, reschedule_service, schedule_guard, views, entrypoints, settings_load, locales. Production: merges alone in a quiet window; one revert.
<!-- SECTION:PLAN:END -->
