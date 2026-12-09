---
id: TASK-145.10.6.3
title: 'M4b.3 Postmortem meeting: cancel and follow-up, the booking key chain'
status: To Do
assignee: []
created_date: '2026-12-09T19:03:00Z'
updated_date: '2026-12-09T19:03:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.10.6.2
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.10.6
priority: medium
ordinal: 584000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M4b.3 (production), plan v2 approved 2026-12-09 (TASK-145.10.6 comment). Cancel (role-checked, a Slack confirm object on the button) re-reads the event (ended: refused, never deleted), deletes it with sendUpdates=all (410 is success), removes the reference by replace_reference(None, expected_vendor_id), posts the notice and sends incident_retro_cancelled. Booking walks the key chain from after:<reference id> or first: a key whose event was deleted (NOT_FOUND) or that replays an ended meeting moves on to after:<that id>, bounded by the typed max_meetings setting (default 10, 1-50). A reference naming an ended meeting makes the schedule a follow-up (role-checked) that replaces it; a missing meeting opens the schedule view with a line that it was deleted from the calendar. incident-management.md Postmortem section amended (one upcoming meeting; cancel; follow-up; the expansions line names DRAFT-15 only); DRAFT-8 archived (calendar reminders, TASK-192). Before merge: H17's live check confirms a deleted event's id is refused on insert. Branch stack-m/task-145.10.6.3-meeting-cancel-follow-up.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Cancel is role-checked, confirmed, deletes the event and removes the reference by compare-and-set; an ended meeting is never deleted; notice and incident_retro_cancelled event
- [ ] #2 Booking walks the key chain past deleted and ended meetings, bounded by max_meetings; an ended meeting's follow-up is role-checked and replaces the reference
- [ ] #3 A missing meeting opens the schedule view saying it was deleted from the calendar
- [ ] #4 incident-management.md Postmortem section amended, DRAFT-8 archived, TASK-192 and TASK-191 comments; doc-17 updated; ruff, mypy (no new errors in touched files), the four make checks and the full pytest pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (plan v2; TASK-145.10.6 comment), outline; steps refined at pickup. ~300 production lines / 8 files. 1 max_meetings setting + base.toml. 2 schedule.py key walk replacing first/recreated_key; ended reference = follow-up (role check, walk). 3 service/meeting.py cancel (role check, re-read, delete, replace_reference(None, expected_vendor_id), notice, incident_retro_cancelled). 4 views and handlers: Cancel with a confirm object, follow-up schedule view, missing line. 5 locales; incident-management.md Postmortem section (expansions line without DRAFT-8) and Changes line; doc-17. 6 backlog by CLI: archive DRAFT-8 with a note; TASK-192 comment (meeting_state) and TASK-191 comment (events, refusal, chat actor reference) if not sent with M4b.2. Before merge: H17 live check of the deleted-id 409. Tests: cancel_service, schedule_key_chain, follow-up, views, entrypoints, settings_load.
<!-- SECTION:PLAN:END -->
