---
id: TASK-207.4
title: 'Declare later phase: independent calls concurrent, record writes serial'
status: To Do
assignee: []
created_date: '2026-12-09T14:26:00Z'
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
- [ ] #1 The later phase's independent external calls run concurrently with asyncio.gather(return_exceptions=True) while record writes stay serial; a test with gated fakes shows the report copy and the video call create overlap and both references stored with no INCIDENT_RECORD_CONFLICT
- [ ] #2 Posts in the incident channel keep today's order; a failed report copy still stores the video call; an unexpected exception in one branch is raised only after every branch finished and each created reference is stored
- [ ] #3 Concurrent Google calls each run on their own service and Http (outbound-clients.md Threads); an adapter test asserts it
- [ ] #4 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass, with output recorded in the notes
<!-- AC:END -->
