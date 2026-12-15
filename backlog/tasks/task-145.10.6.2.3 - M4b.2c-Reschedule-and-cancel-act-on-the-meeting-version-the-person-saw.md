---
id: TASK-145.10.6.2.3
title: M4b.2c Reschedule and cancel act on the meeting version the person saw
status: Done
assignee: []
created_date: '2026-12-15T16:57:00Z'
updated_date: '2026-12-15T18:15:00Z'
labels:
  - incident
  - features
dependencies: []
parent_task_id: TASK-145.10.6.2
ordinal: 613000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Found by H35/H110 on the dev workspace (2026-12-15): with the reschedule view open in two windows, both submissions moved the event (16:51:07 and 16:51:09 UTC), because reschedule re-reads the meeting at submission and patches at that version, so the version the person saw is never compared and Calendar's If-Match never refuses. Cancel has the same gap: its button carries the meeting id only. The scheduled view records the meeting version (Calendar's etag) it displayed; Reschedule and Cancel act on that version, so a meeting changed by someone else in the meantime answers the existing EN/FR 'changed' outcomes (result.changed, result.cancel_changed) with nothing written, posted or sent. A view opened before the deploy (no version recorded) keeps today's behaviour.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A reschedule submitted from a view whose meeting has changed since the scheduled view showed it is refused with result.changed: nothing is patched, posted or sent (two-window case, fake and Google adapter tests)
- [x] #2 A cancel pressed on a scheduled view whose meeting has changed since it was shown is refused with result.cancel_changed: nothing is deleted, posted or sent
- [x] #3 The patch and the delete send the viewed version as If-Match, so a change landing between the re-read and the write is still refused (412 -> CHANGED)
- [x] #4 A view with no recorded version (opened before the deploy) behaves as today: the version read at submission is used
- [x] #5 After a successful reschedule the refreshed scheduled view records the new version, so a second reschedule from it succeeds
- [x] #6 incident-management.md's 2026-12-10 'patched at the version read' line gets a Changes line; ruff, mypy (no new errors in touched files), the make checks and the full pytest pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (2026-12-15, against main b2575d25; single PR from main, ~60 production lines in 3 files plus tests).

Evidence: H110 second run, 2026-12-15 16:50-16:52 UTC, incident 49348f00, meeting 90u1…: two reschedules 2 s apart both landed (previous_start of the second = the first's new time). Cause: meeting.reschedule (:290) reads the meeting through meeting_state at submission and patches with if_version=meeting.version (:388), the version it has just read; cancel (:465) does the same. The view's private_metadata (slack_views.view_metadata :76) holds only the channel and languages, and the Cancel button's value (:195) only the meeting id.

1. Views record the version shown. slack_views.view_metadata gains an optional meeting_version (written only when given); a new read_meeting_version(private_metadata) -> str | None returns it, None for a view without it (opened before the deploy) or unparsable metadata. build_scheduled_view writes meeting.version; build_reschedule_view takes the version and writes it; the Cancel button's value stays the meeting id (the version goes in the view's metadata, which the block_actions payload carries).
2. The press passes the scheduled view's version on. handle_reschedule_press reads read_meeting_version from the scheduled view (body.view) and, when prepare_reschedule's re-read meeting has a different version, shows result.changed in the pushed view (the error view with that key) instead of the pickers; otherwise it builds the reschedule view with the viewed version. _beneath_view (refresh after a reschedule) builds the scheduled view from the re-read meeting, so it records the new version (AC #5).
3. Service. RescheduleRequest and CancelRequest gain seen_version: str | None = None. In reschedule, after the ENDED/MISSING checks: when seen_version is set and differs from meeting.version, return CHANGED before the role holders, the search or any write; the patch sends if_version=request.seen_version or meeting.version. Cancel: the same comparison after its id check, and delete(if_version=request.seen_version or meeting.version). The Google adapter is unchanged: it already maps 412 to WRITE_CONFLICT and the service maps that to CHANGED.
4. Tests (TDD, failing first):
   - service, with the in-memory scheduler: reschedule with a stale seen_version -> CHANGED, scheduler.patches empty, no notice, no event; with the current version -> RESCHEDULED; seen_version None -> today's path; cancel likewise (deletions empty).
   - Google adapter: the patch and the delete send If-Match with the given version (existing request-capture test pattern).
   - Slack entrypoints: the scheduled view's metadata carries the version; the press with a changed meeting pushes the changed view; the submission passes the pushed view's version into RescheduleRequest; the cancel press passes the scheduled view's version; a view without one passes None.
   - The two-window case end to end on the fake: two pushed views with the same version, the first submission moves the meeting, the second gets result.changed and the meeting moved once.
5. ADR: incident-management.md Changes line: reschedule and cancel act on the version the person was shown (the scheduled view's), and a meeting changed since then is refused with nothing written; the 2026-12-10 "patched at the version read" now means that version.

Rollout: production code, behaviour change only in the race (a stale view now says the meeting changed instead of overriding); views open across the deploy keep today's behaviour. One git revert undoes it. No setting, no SSM, no migration.
Human check after deploy (closes H35 and the H110 two-window part): the two-window test on the dev workspace: the second submission shows "The retro changed while you were choosing…" and the event moved once; the same with Cancel in the second window.
Notices: no user announcement (a refusal in a race nobody relies on); no change notice (internal).

Open question:
- OQ1 cancel in scope. (a) Recommended: yes. Same cause, and result.cancel_changed already tells the person "the retro changed while this window was open", which today is only true for a change in the read-to-delete gap; the change is a few lines on the same path. (b) Reschedule only; cancel keeps deleting whatever the meeting has become, so a person with an old view can cancel a retro someone else just moved.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15 (human, H118): plan approved; OQ1 (a): cancel in scope.

2026-12-15: implemented in clone /home/vscode/clones/resched-165635 on main b2575d25. view_metadata records meeting_version (written only when given); read_meeting_version returns None when absent or unparsable. The scheduled view records meeting.version; the reschedule press compares it with the re-read meeting and pushes result.changed instead of the pickers when it differs; the reschedule view carries it to the submission. RescheduleRequest and CancelRequest gain seen_version: a different version is refused as CHANGED before any read of invitees, search or write (logged as the 412 paths are), and the patch and delete send it as If-Match (falling back to the version read). The view refreshed after a reschedule records the new version. Production: slack.py, slack_views.py, meeting.py (+56/-14).
Tests (18 new; service, views and entrypoints, including the two-window case on the fakes: one move, the second submission refused): AC #1-#5. The Google adapter's If-Match on patch and delete is already asserted by test_incident_core_meeting_scheduler_change.py. Gates: ruff; check-import-contracts 20 kept; settings-key-ownership, package-shape, test-seams, task-references OK; mypy 28 errors in 8 files (baseline); targeted tests/unit/features/incident 3887 passed.

Full pytest tests --ignore=tests/smoke: 10879 passed, 8 skipped.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Reschedule and cancel act on the meeting version the person was shown: the scheduled view records Calendar's etag, a meeting changed since then is refused with the existing changed outcomes and nothing written, and the shown version goes to Calendar as If-Match. Views without a recorded version keep the version read at submission.
<!-- SECTION:FINAL_SUMMARY:END -->
