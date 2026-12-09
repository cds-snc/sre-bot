---
id: TASK-207.2
title: >-
  Declare modal kept open and updated by view id; no view opened on an expired
  trigger
status: To Do
assignee: []
created_date: '2026-12-09T14:25:00Z'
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
- [ ] #1 A valid submission acks with response_action update to the launching view, and once the declarer is invited the view is updated by its view id to the success view naming the channel; no view is opened on the submission's trigger after the declare runs
- [ ] #2 A refused declare or one without a channel updates the view to a notice and keeps the direct message; a failed view update logs incident_declare_view_update_failed and sends the declarer the channel link in a direct message
- [ ] #3 The submission handler runs the declare, the follower warning and the Sentinel event in one event loop
- [ ] #4 decisions/transport-slack.md Ack-then-work states the late-outcome rule for view submissions with a dated Changes line; the declare pin's ack and success-view assertions are edited as a named change of kind (b) citing it, listed in the PR body
- [ ] #5 A dev-workspace declare shows the view updated in place after the update ack; the result is recorded in the notes
- [ ] #6 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass, with output recorded in the notes
<!-- AC:END -->
