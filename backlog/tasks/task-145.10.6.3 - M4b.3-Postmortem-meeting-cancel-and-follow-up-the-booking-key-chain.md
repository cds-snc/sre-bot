---
id: TASK-145.10.6.3
title: 'M4b.3 Postmortem meeting: cancel and follow-up, the booking key chain'
status: Done
assignee: []
created_date: '2026-12-09T19:03:00Z'
updated_date: '2026-12-15T20:57:00Z'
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
- [x] #1 Cancel is role-checked, confirmed, deletes the event and removes the reference by compare-and-set; an ended meeting is never deleted; notice and incident_retro_cancelled event
- [x] #2 Booking walks the key chain past deleted and ended meetings, bounded by max_meetings; an ended meeting's follow-up is role-checked and replaces the reference
- [x] #3 A missing meeting opens the schedule view saying it was deleted from the calendar
- [x] #4 incident-management.md Postmortem section amended, DRAFT-8 archived, TASK-192 and TASK-191 comments; doc-17 updated; ruff, mypy (no new errors in touched files), the four make checks and the full pytest pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (plan v2; TASK-145.10.6 comment), outline; steps refined at pickup. ~300 production lines / 8 files. 1 max_meetings setting + base.toml. 2 schedule.py key walk replacing first/recreated_key; ended reference = follow-up (role check, walk). 3 service/meeting.py cancel (role check, re-read, delete, replace_reference(None, expected_vendor_id), notice, incident_retro_cancelled). 4 views and handlers: Cancel with a confirm object, follow-up schedule view, missing line. 5 locales; incident-management.md Postmortem section (expansions line without DRAFT-8) and Changes line; doc-17. 6 backlog by CLI: archive DRAFT-8 with a note; TASK-192 comment (meeting_state) and TASK-191 comment (events, refusal, chat actor reference) if not sent with M4b.2. Before merge: H17 live check of the deleted-id 409. Tests: cancel_service, schedule_key_chain, follow-up, views, entrypoints, settings_load.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-14: implemented on main fe7fc566, branch task-145.10.6.3-meeting-cancel-follow-up, as the approved plan. Choices made at pickup: (1) MeetingScheduler.meeting_id(key), no call, names the meeting of a used key, because a booking under a deleted key cannot return it; only a permanent NOT_FOUND counts as a deleted key, so a wrong calendar id (a NOT_FOUND status) fails. (2) The Cancel button carries the meeting id shown: when the record names another meeting nothing is deleted. (3) After an ended meeting the schedule view opens only for a person who may book a follow-up; anyone else is told privately which roles may, and the submission checks again. (4) A first line about the previous meeting (ended or deleted) is its own block, kept by a preview's redraw. (5) A reference that could not be removed after a cancel is logged; the next schedule reads it as a deleted meeting and replaces it. Size: about 500 added lines in 16 files under app/, over the plan's 300, a third of it catalogue lines, docstrings and settings. Gates: ruff clean, mypy 28 errors in 8 files (main's baseline, none touched), pytest 10622 passed and 8 skipped, import contracts, package shape, test seams, fake coverage, task references and settings key ownership ok. Open human check before the merge (dev workspace): cancel a retro and book again (a deleted event's id is refused on insert, H17), and book a follow-up to a past one.

2026-12-14: cancel and its channel message confirmed by a human on the dev workspace. Still open before the merge: book again after a cancel, and a follow-up to a past retro. Rebased on main 419dfc67; only the incident-management.md Changes list conflicted.

2026-12-15: dev-workspace checks confirmed by the human after #2014 (TASK-145.10.6.2.3) deployed: two-window reschedule (the second submission says the retro changed, the event moved once), stale cancel (says the retro changed, the meeting stays), the scheduled view underneath shows the new time, and a follow-up to a past retro shows 'The last retro took place …' with the past event kept. Cancel, book-again after a cancel (deleted keys refused, new event booked) and the follow-up to a past retro confirmed 2026-12-14/15 (H110).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Cancel and follow-up with the booking key chain, merged in #2007; dev-workspace checks (cancel and its channel message, book again after a cancel, stale cancel refused after #2014, follow-up to a past retro) passed 2026-12-15.
<!-- SECTION:FINAL_SUMMARY:END -->
