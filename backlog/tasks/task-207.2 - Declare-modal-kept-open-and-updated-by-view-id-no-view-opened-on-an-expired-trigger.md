---
id: TASK-207.2
title: >-
  Declare modal kept open and updated by view id; no view opened on an expired
  trigger
status: Done
assignee: []
created_date: '2026-12-09T14:25:00Z'
updated_date: '2026-12-09T15:42:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-207.1
references:
  - decisions/transport-slack.md
  - decisions/migration.md
  - app/features/incident/response/entrypoints/slack_declare.py
parent_task_id: TASK-207
priority: high
ordinal: 579000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 2 of TASK-207 (row 18.L13). Today the submission's empty ack closes the declare modal and the success view opens on the submission's trigger_id only after the whole declare; Slack trigger ids expire after 3 s, so it most likely fails (incident_declare_success_view_failed).

Q1 (a) (human 2026-12-09): a valid submission acks with response_action update to the launching view ("Launching incident process..."); declare() takes an optional DeclareProgress (response/service/declare.py, a service-owned Protocol, async joined(incident)) called once after the invite step when a conversation exists; the Slack entry point's implementation updates the view by its id to the success view naming the channel (reply.update_view through asyncio.to_thread). A refused declare or one without a channel updates the view to a notice with the existing reply text and keeps the direct message. A failed view update (the user closed it, or Slack refuses an update after a submission) logs incident_declare_view_update_failed and sends the declarer the channel link in a direct message. The three asyncio.run calls of the submission handler become one. The success open_view on the trigger is deleted.

decisions/transport-slack.md Ack-then-work gains (gap found at planning): a view submission whose outcome comes after the work never opens a view on its trigger then; it keeps the modal with a response_action update and updates it by view id, or closes and reports through chat.postMessage. The declare pin (tests/integration/legacy_surface/test_incident_declare_surface.py: the empty ack and the success views_open on the trigger) is edited as a named change of kind (b) citing that sentence (migration.md rule 4; precedent TASK-145.8.9), listed in the PR body. Before the PR opens, one dev-workspace declare confirms the view keeps its id after the update ack (Slack's pages do not state it).

TASK-151 keeps its other callers; this slice removes the declare's trigger-id success view (comment on TASK-151 with the PR). User announcement: the modal now shows the channel link.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A valid submission acks with response_action update to the launching view, and once the declarer is invited the view is updated by its view id to the success view naming the channel; no view is opened on the submission's trigger after the declare runs
- [x] #2 A refused declare or one without a channel updates the view to a notice and keeps the direct message; a failed view update logs incident_declare_view_update_failed and sends the declarer the channel link in a direct message
- [x] #3 The submission handler runs the declare, the follower warning and the Sentinel event in one event loop
- [x] #4 decisions/transport-slack.md Ack-then-work states the late-outcome rule for view submissions with a dated Changes line; the declare pin's ack and success-view assertions are edited as a named change of kind (b) citing it, listed in the PR body
- [x] #5 A dev-workspace declare shows the view updated in place after the update ack; the result is recorded in the notes
- [x] #6 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass, with output recorded in the notes
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (approved 2026-12-09 with TASK-207, Q1 (a); tmp/task-207/plan.md slice 207.2).
1. Tests first: entrypoint (ack response_action update with the launching view; views_update by the submitted view id to the success view after DeclareProgress.joined; notice view on a refused record and on no channel, the DM kept; a submission refused while its own declare runs leaves the view to that run and only DMs; a failed update DMs the channel link; one event loop), views (build_notice_view), run (joined once after the invite; never without a conversation), the declare pin's ack and success-view assertions edited as a named change of kind (b) citing transport-slack.md Ack-then-work.
2. declare.py: DeclareProgress Protocol (async joined(incident)), optional progress argument on declare(), called in in_conversation right after the invites, only when a conversation exists.
3. slack_declare.py: ack(response_action=update, view=build_loading_view(locale)); _ViewProgress updates by view id through asyncio.to_thread, logs incident_declare_view_update_failed and DMs success.user_added with the channel on failure; _notice for record_failed and conversation_failed; DECLARE_IN_PROGRESS DMs only; _submitted runs declare, follower warning and the Sentinel event in one asyncio.run; the trigger-id views_open deleted.
4. slack_declare_views.py: build_notice_view(locale, text).
5. decisions/transport-slack.md Ack-then-work sentence with a dated Changes line; comment on TASK-151.
6. Gates; dev-workspace declare (AC #5) before the PR opens.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09, implemented on main 0522bbf4 (branch task-207.2-declare-modal-in-place, commit 3d8a237ba1763cff0d8197e2d06a3e9e21466736).
- AC #1: slack_declare.py acks response_action update with build_loading_view; _ViewProgress.joined updates the submitted view by its id to build_success_view after the invites (declare.py in_conversation); the trigger-id views_open is deleted. Tests: test_a_valid_submission_acks_once_..., test_the_open_modal_is_updated_by_its_view_id_..., the pin's success-view assertions.
- AC #2: record_failed and conversation_failed update the view to build_notice_view and keep the DM; a failed update logs incident_declare_view_update_failed and DMs success.user_added with the channel. Refinement: a DECLARE_IN_PROGRESS refusal (a duplicate submission of the same view) only DMs, since the running declare owns the view and a notice could overwrite its success view.
- AC #3: _submitted runs declare, _warn_followers and the Sentinel event in one asyncio.run (test counts one).
- AC #4: transport-slack.md Ack-then-work sentence and 2026-12-09 Changes line; pin edits (kind (b), comment citing it) in test_declare_submission_creates_the_channel_... (ack body, views_update by VIEW_ID) and test_declare_submission_shows_the_success_modal_in_the_forms_locale.
- AC #6: ruff check . (All checks passed); eleven make checks OK (contracts 17 kept, 0 broken); mypy 28 errors in 8 files (main's baseline, none in a touched file); pytest tests --ignore=tests/smoke: 9631 passed, 11 warnings in 317.78s (flock, 15:17-15:23 UTC).
- Rebase on 207.1: declare.py (module docstring, the in_conversation call in _run, the invite lines) and the run test's imports and _declare helper conflict; keep both. The view update then counts in 207.1's messages lap (messages_duration_s).
- TASK-151 commented.
- AC #5 (human, 2026-12-09, dev workspace, /dev-incident on 3d8a237b): the modal stayed open and switched in place from the launching view to the success view with the channel link, so the submitted view keeps its id after the update ack. The human noted the wait in the modal is still long: with 207.2 alone the update comes after the invites, near the end of the declare; 207.3 moves the invites and the update right after the channel.

2026-12-09, Stack D: rebased onto 207.1 (#1954, 0766e661) as layer 2 (human asked to stack 207.3 above 207.1 and 207.2). Conflicts kept both sides: declare.py docstring, the in_conversation call between clock laps, the invite timing followed by progress.joined; the run test docstring. Response tests 589 passed on the rebased tree.

2026-12-09 review (Copilot on #1955, two threads; own commit): (1) DeclareProgress.joined is told only when the declarer's invite call succeeded (a failed group read alone still tells it); when the invite failed, the handler shows a notice with reply.resources_failed and the channel link and sends the same text by DM (incident_declare_declarer_not_invited). (2) A redelivered submission's update ack could put the launching view back after the success view: Slack's pages (handling-user-interaction, using-socket-mode, modals; read 2026-12-09) do not state whether a view_submission is ever redelivered, so the handler shows the success view once more when the run ends if it was shown during the run (a failed refresh logs incident_declare_view_refresh_failed at info, no DM). The pin's success view is read from the last views_update, all by the submitted view id. Tests: test_the_progress_is_not_told_when_the_declarers_invite_failed, test_a_group_that_cannot_be_read_still_tells_the_progress_once_the_declarer_is_invited, test_a_declarer_whose_invite_failed_sees_a_notice_with_the_channel_and_gets_it_by_direct_message, the success test expects two updates.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The declare modal stays open after Submit (response_action update to the launching view) and is updated by its view id to the success view with the channel link once the declarer is invited; a closed modal gets the link by DM; a refused declare or one without a channel shows a notice and keeps the DM; one event loop per submission. transport-slack.md Ack-then-work states the rule. Dev-workspace declare confirmed the in-place update. Gates green on 0522bbf4 (pytest 9631, mypy 28/8 baseline).
<!-- SECTION:FINAL_SUMMARY:END -->
