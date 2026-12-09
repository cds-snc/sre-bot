---
id: TASK-207.4
title: 'Declare later phase: independent calls concurrent, record writes serial'
status: Done
assignee: []
created_date: '2026-12-09T14:26:00Z'
updated_date: '2026-12-09T19:56:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-207.3
references:
  - decisions/outbound-clients.md
  - app/features/incident/response/service/declare.py
parent_task_id: TASK-207
priority: high
ordinal: 581000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 4 of TASK-207 (row 18.L13). In the later phase: asyncio.gather(..., return_exceptions=True) over the on-call lookup, the report copy, the Meet create, topic, purpose and canvas; then set_reference(REPORT) then set_reference(VIDEO_CALL), one at a time (set_reference needs the current version; _Steps._keep replaces self.incident); then gather(the report's placeholders with the on-call people, the on-call invite); posts in the incident channel stay serial in today's order; list row last.

gather, not asyncio.TaskGroup (approved with the plan, 2026-12-09): TaskGroup cancels the remaining tasks when one raises (Python docs), but a cancelled await does not stop a to_thread call already running (outbound-clients.md Async ports), so a created document or Meet space would go unrecorded, against incident-management.md's Declare paragraph. With gather every branch finishes, each created reference is stored, then the first unexpected exception is raised; an outer cancellation still cancels the gather.

Google services: outbound-clients.md Threads ("Share a Resource across threads only when each request builds its own Http") already holds: each step builds its own service and Http; no change to integrations/google_workspace/client.py (TASK-207 AC #6 reworded, Q5).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The later phase's independent external calls run concurrently with asyncio.gather(return_exceptions=True) while record writes stay serial; a test with gated fakes shows the report copy and the video call create overlap and both references stored with no INCIDENT_RECORD_CONFLICT
- [x] #2 Posts in the incident channel keep today's order; a failed report copy still stores the video call; an unexpected exception in one branch is raised only after every branch finished and each created reference is stored
- [x] #3 Concurrent Google calls each run on their own service and Http (outbound-clients.md Threads); an adapter test asserts it
- [x] #4 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass, with output recorded in the notes
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 with TASK-207's plan (human; gather over TaskGroup decided with it). Layer 4 of Stack D (doc-20), branch task-207.4-declare-later-concurrent on task-207.3-declare-early-phase.

1. Tests first (test_incident_response_declare_run.py): gated fakes (each waits on an asyncio.Event the other sets, bounded by a timeout) prove the report copy and the Meet create run at once; a store that refuses a reference write starting while another runs (INCIDENT_RECORD_CONFLICT) proves the writes are serial and both references are stored; the channel's posts and bookmarks keep today's order with a slow report copy; a failed report copy still stores the video call; an exception in either call is raised only after the other finished and its reference is stored, and the run claim is released.
2. Adapter test (test_incident_core_google_services_concurrent.py): the report copy, the Meet create and the placement's schedule read awaited at once each build their own service and Http, on three worker threads (a barrier proves they overlap); outbound-clients.md Threads; no change to integrations/google_workspace/client.py (TASK-207 Q5).
3. declare.py: _Steps.later(): gather(on-call lookup, report copy, Meet create, set-up (topic, purpose, canvas at once), return_exceptions=True); set_reference(REPORT) then set_reference(VIDEO_CALL), serial through _keep; first exception raised in branch order; gather(report placeholders with the on-call people, on-call invite); posts serial in today's order (report, video call, severity, source alert, on-call notice, next steps); list row last in _run. _Clock gains timed() (overlapping steps) and restart(); incident_declared gains duration_s (the run), since the later steps' durations overlap.
4. decisions/incident-management.md Declare: the later part's order and concurrency, dated Changes line (the on-call invite moves before the links and messages).
5. TASK-207's own edits: AC #1 in seconds, AC #6 reworded per Q5, coordinator ACs (every subtask Done; before/after figures). doc-20 refreshed.
Blast radius: up to 6 calls at once per declare (Drive read, Drive copy, Meet create, and the set-up's three Slack calls); one revert.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09 gates (clone on the shared venv, uv run --no-sync): ruff check . All checks passed; ruff format clean; lint-imports 19 kept, 0 broken; check_settings_key_ownership OK; check_package_shape OK (2 baselined); check_test_seams OK (38 + 4 baselined); check_task_references OK (89 baselined); check_fake_coverage OK (3 baselined); mypy . 28 errors in 8 files (main's baseline: infrastructure/i18n, modules/role, modules/webhooks), none in a touched file (the run test file's three _event errors from TASK-207.1 fixed); pytest tests --ignore=tests/smoke: 9724 passed, 11 warnings in 330.18s. incident_declared gains duration_s (the whole run), since the later phase's step durations overlap. decisions/incident-management.md Declare: the later part's order and concurrency; the on-call invite now precedes the links and messages.

Review (#1960, Copilot declare.py:483, 2026-12-09): later() no longer re-raises before the followers: a raised call counts as failed (on-call: nobody, the on-call-unavailable notice; set-up: failed), the stored report is filled, the on-call invite and the channel's posts run, then the first exception is raised; a retry skips what the record names, so nothing is left undone. Tests: a raising Meet create and a raising on-call lookup still fill the report and post; a retry after a raise leaves the report filled and posts nothing twice. incident-management.md Declare sentence amended. Docstring wording fixed (each step's duration in seconds).

Review commit gates (2026-12-09, clone over b5fc9c53): ruff check and format; lint-imports 19 kept; settings key ownership, package shape, test seams, task references OK; mypy 28 errors in 8 files (main baseline, none touched); full pytest 9727 passed (19:50 UTC).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The declare's later phase runs the on-call lookup, report copy, Meet create and channel set-up at once (gather, return_exceptions=True), writes the report and video call references one at a time, then fills the placeholders and invites the on-call people at once, and posts in today's order; incident_declared gains duration_s; incident-management.md Declare amended.
<!-- SECTION:FINAL_SUMMARY:END -->
