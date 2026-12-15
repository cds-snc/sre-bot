---
id: TASK-145.10.6
title: >-
  M4b Postmortem meeting lifecycle: one upcoming meeting, reschedule, cancel,
  follow-up
status: Done
assignee: []
created_date: '2026-11-20T22:05:00Z'
updated_date: '2026-12-15T20:57:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.10.5
parent_task_id: TASK-145.10
priority: medium
ordinal: 537000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M4b. One upcoming meeting per incident, claimed before booking (per-incident IdempotencyStore claim, as the TASK-145.7.5 I1-I5 rules). The calendar owns the time, the record holds only the reference; state is derived, never stored: none, upcoming (event end in the future), ended, missing (event deleted outside the bot: recreated by the next schedule, M2b rule with key <incident_id>:postmortem:after:<deleted id>; the scheduled view offers Recreate when it finds the event missing). The command and nudge button show the scheduled view (time in viewer locale, link, attendees; Reschedule, Cancel, Close) when a meeting exists. Reschedule patches the same event (sendUpdates=all; next free slot or picked date and time; attendees editable); cancel confirms, deletes with notifications and clears the reference; an ended meeting is never patched or deleted and a follow-up session replaces the reference. System timeline kinds postmortem_meeting_scheduled, _rescheduled, _cancelled; bilingual channel posts; audit events. Merges soon after M3 (hand edits on the shared calendar are risky). ADR: incident-management.md Postmortem paragraph and :44 line. Branch stack-m/145.10.6-meeting-lifecycle.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 TASK-145.10.6.1 (M4b.1) is merged
- [x] #2 TASK-145.10.6.2 (M4b.2) is merged
- [x] #3 TASK-145.10.6.3 (M4b.3) is merged
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Coordinator of TASK-145.10.6.1 (M4b.1, dark), TASK-145.10.6.2 (M4b.2, scheduled view and reschedule) and TASK-145.10.6.3 (M4b.3, cancel and follow-up), Stack M above TASK-145.10.5 (#1951); plan v2 approved 2026-12-09 (comment of that date). Each subtask carries its own plan, ACs, tests and ADR edits; this task writes no code and is Done when the three are merged. Merge order: #1951 once M4b.1 is submitted; M4b.1 once M4b.2 is submitted; M4b.2 and M4b.3 each alone in a quiet window, one git revert each. Blast radius: M4b.2 moves events on the shared retro calendar and notifies invitees; M4b.3 deletes events and removes references; revert restores the previous layer (events changed stay changed). Before M4b.3 merges: H17's live check confirms Calendar refuses (409) an insert with a deleted event's id.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15: dev-workspace checks confirmed by the human after #2014 (TASK-145.10.6.2.3) deployed: two-window reschedule (the second submission says the retro changed, the event moved once), stale cancel (says the retro changed, the meeting stays), the scheduled view underneath shows the new time, and a follow-up to a past retro shows 'The last retro took place …' with the past event kept.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-25T15:18:00Z

---

2026-11-25 (TASK-145.10.2 rulings, OQ3): the MeetingRequest.idempotency_key passed to create is stable across re-claims of one booking attempt, e.g. <incident_id>:postmortem:<booking generation>, the generation advancing only after a cancel or a missing event. Never the ConditionalWriteStore claim token: it is issued per NEW claim, so a re-claim after a timed-out insert would get a new key and book a second event. Patch is one attempt; If-Match with get's etag is its end state (TASK-87.1).

---

created: 2026-11-25T20:12:00Z

---

2026-11-25 (TASK-145.10.3 M2b plan D6, approved): M2b's schedule shows an existing meeting and books nothing (outcome ALREADY_SCHEDULED with time, link and attendees); this layer turns that view into the scheduled view with Reschedule, Cancel and Close (AC #2-#3). A meeting deleted outside the bot (get NOT_FOUND: 404, 410 or cancelled) is recreated by M2b's next schedule: a new search, a new booking with key <incident_id>:postmortem:after:<deleted meeting id>, the reference replaced, a channel notice, INFO postmortem_meeting_recreated. The old time is not reused; if the TASK-145.10.2 A1 live check shows a cancelled event keeps its times, this layer may offer 'same time' first. Description and AC #1 'missing' wording changed accordingly (was: reference cleared, logged, schedule offered). Language: channel posts in LanguagePolicy.shared_languages, views and replies in reply_languages (decisions/languages.md), replacing 'bilingual'.

---

created: 2026-12-01T19:29:00Z

---

2026-12-01 (#1888 review): a booking whose channel notice was not posted (failed post, or the process stopped after the reference write) is not repaired by the next schedule, which shows the existing meeting and posts nothing (TASK-145.10.3 D6). The person who booked is told when the post failed. This task's plan decides whether its claim completes only after the notice, or leaves it to the outbox (TASK-34).

---

created: 2026-12-09T00:34:00Z

---

2026-12-09 (from TASK-145.10.5, M4a): before each change to a booked meeting (reschedule, cancel, follow-up), call core/api.py check_incident_role(incident, user_id, roles) with the roles from a typed [incident_postmortem] meeting-change roles setting (default incident_commander, operations_lead, postmortem_owner), added here with its first consumer; answer a refusal (INCIDENT_ROLE_REQUIRED) privately with EN/FR catalogue keys added here. A success names the role held, or None for the declarer fallback (nobody holds an allowed role).

---

created: 2026-12-09T19:02:00Z

---

2026-12-09 (human): plan v2 APPROVED as recommended, after the program-scope assessment (ADRs, open backlog docs, prior Stack M rulings, upcoming tasks, cited sources; full text and sources in the plan below and in the subtasks). OQ1 optimistic concurrency, no lock: the records contract's update guard accepts a nested AttributePath, and IncidentStore.replace_reference is a compare-and-set on the reference's vendor_id (v1's lease dropped: no fencing, and reliability.md's 2026-11-27 guarded-update ruling). OQ2 cancel deletes the event and removes the reference by compare-and-set; the next booking walks the key chain (first, after:<id>, ...: a deleted key or a replayed ended meeting moves on; max_meetings setting, default 10, 1-50) = the M2a OQ3 generation, derived; the adapter's deleted-key result carries ErrorCode.NOT_FOUND; no 'same time' offer (a deleted event keeps only its id). OQ3 reschedule, cancel and follow-up call check_incident_role with [incident_postmortem] meeting_change_roles (default IC, OL, PO); booking with no upcoming meeting (first, after a cancel, after a deletion outside the bot) stays open to any member; checked when the action's view opens and on submission; EN/FR refusal keys error.role_required and error.meeting_ended. OQ4 reschedule changes the time only by default (attendees omitted from the patch, hand-added invitees kept); search: role holders must attend, the event's other invitees invited; optional picked date and time (no calendar check, said in the outcome) and optional replace-invitees pickers. OQ5 settled by the ADR (TASK-34 outbox). OQ6 no timeline kinds (TASK-147.1 owns the timeline; incident-management.md:44 keeps history in the audit trail): incident_retro_rescheduled and incident_retro_cancelled log events beside incident_retro_scheduled; TASK-191 maps them and the refusal to audit records and decides the chat-surface actor reference; the postmortem TODO(TASK-122) lines become TODO(TASK-191) where touched. OQ7 split: TASK-145.10.6.1 (M4b.1 dark: AttributePath guards, replace_reference, NOT_FOUND code, reliability.md and incident-management.md:44), TASK-145.10.6.2 (M4b.2 scheduled view and reschedule), TASK-145.10.6.3 (M4b.3 cancel and follow-up); this task becomes their coordinator. OQ8 the ADR's 'Meeting management (DRAFT-8)' expansion line is fixed in M4b.3 and DRAFT-8 is archived (calendar reminders cover the pre-meeting reminder, TASK-192 the no-meeting nudge).

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
M4b coordinator done: M4b.1 (#1962), M4b.2 (#1964, #1969, #2014) and M4b.3 (#2007) merged and deployed; the meeting lifecycle (one upcoming meeting, reschedule, cancel, follow-up) verified on the dev workspace 2026-12-15.
<!-- SECTION:FINAL_SUMMARY:END -->
