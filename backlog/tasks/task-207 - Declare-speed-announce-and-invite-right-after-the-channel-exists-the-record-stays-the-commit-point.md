---
id: TASK-207
title: >-
  Declare speed: announce and invite right after the channel exists; the record
  stays the commit point
status: In Progress
assignee: []
created_date: '2026-12-09T00:51:00Z'
updated_date: '2026-12-09T17:54:00Z'
labels:
  - incident
  - features
  - slack
dependencies: []
references:
  - decisions/incident-management.md
  - decisions/transport-slack.md
  - app/features/incident/response/service/declare.py
  - app/features/incident/response/entrypoints/slack_declare.py
  - app/integrations/google_workspace/client.py
priority: high
type: feature
ordinal: 577000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
PROBLEM
After the declare modal closes, about 5 s pass before the declarer sees the incident channel and the announcement lands in the announcement channel (observed in production, 2026-12-08). The record write is not the cost: it is one conditional put, and the channel is created about 0.5 s after the ack. The declarer can't see the channel until the invite step, and the announcement waits behind everything _run does one step at a time (response/service/declare.py):

record -> channel + binding -> on-call (Drive get_metadata for the schedule, then the on-call source) -> report (Drive files.copy, set_reference, Docs batchUpdate) -> video call (Meet, set_reference) -> topic, purpose, canvas, 2 bookmarks, 2 posts, severity warning, source alert -> ANNOUNCEMENT -> INVITES -> next steps -> list row -> success view.

WHY EACH CALL IS SLOW (verified 2026-12-09)
- Slack: integrations/slack/client.py builds AsyncWebClient without a session; slack_sdk then opens and closes an aiohttp ClientSession per request, so every Slack call pays a fresh TCP+TLS handshake.
- Google: integrations/google_workspace/client.py::_build_service builds a new service (static discovery parse) and a new httplib2.Http per call.
- The success view opens on the submission's trigger_id only after the whole declare; Slack trigger ids expire after 3 s, so it most likely fails (log event incident_declare_success_view_failed). TASK-151 classifies expired_trigger_id; this task removes the cause on the declare path.
- slack_declare.handle_declare_submission runs three asyncio.run loops (declare, follower warning, event sink).

PROPOSED CHANGES (the record stays first and the commit point)
1. Measure: log each declare step's duration on incident_declared, so the before/after can be compared.
2. Keep the modal open: ack with response_action="update" to a "creating" view, then views.update by view id (no expiry) naming the channel as soon as it exists. Entrypoint only; no ADR change.
3. Early phase (needs an incident-management.md Declare amendment): record -> channel + binding -> announcement -> invite the declarer and the configured groups. The announcement (SlackDeclareTexts.announcement) needs only the record and the channel. Then the later phase: on-call -> report -> video call -> set-up, bookmarks and posts -> invite the on-call people -> next steps -> list row. Retry semantics are unchanged: each step is skipped when its reference is set, each one-time message is posted once through _once, and the invite tolerates already-member accounts.
4. Run the later phase's independent calls at the same time (report copy, Meet create, on-call lookup, topic, purpose, canvas, group-member reads); only filling the report's placeholders waits for the on-call people. Record writes stay one at a time: set_reference requires the current version and _Steps._keep replaces self.incident, so concurrent set_reference calls would conflict (INCIDENT_RECORD_CONFLICT).
5. Build each Google service once per declare step rather than per call, never sharing an httplib2.Http across threads.

SIZE GATE
This exceeds one PR (ADR amendment, service restructure, entrypoint, integrations). /plan-task decomposes it into subtasks. Suggested order: (1) timings, (2) modal update-in-place, (3) ADR amendment + early phase, (4) concurrent later phase + Google service reuse.

OUT OF SCOPE
- Reusing Slack connections across calls: a per-process aiohttp session needs one long-lived event loop, which is TASK-33 (async Bolt). A per-run session here would touch integrations/slack/client.py, which the webhooks work also uses; leave it to TASK-33.
- Classifying gone views and messages in general: TASK-151.

COORDINATION
- TASK-99 also edits declare.py _once (claim release when the post raises); land one before the other and rebase.
- The parallel incident session is on stack L/M (145.12.x list projection, 145.10.x postmortem). Slices 3 and 4 move the list-row step; check TASK-145.12.x for an open append_row change first.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Each declare step's duration in seconds is on the incident_declared log event (TASK-207.1; decisions/observability.md duration sentence)
- [x] #2 The declare modal is updated in place by view id to name the channel once it exists; no view is opened on the submission's trigger_id after the declare runs
- [x] #3 decisions/incident-management.md Declare paragraph is amended with a dated Changes line: after the record and the conversation binding come the announcement and the declarer's and groups' invite, then the on-call lookup, report, video call, set-up, on-call invites and list row
- [x] #4 A test with ordering fakes shows the announcement is posted and the declarer invited before any report, video call or schedule call, and that a failed channel create still writes the record and posts nothing
- [x] #5 The later phase's independent external calls run concurrently while record writes stay serial; a test shows the report and video call references are both stored with no INCIDENT_RECORD_CONFLICT
- [x] #6 Concurrent Google calls each run on their own service and Http (decisions/outbound-clients.md Threads); an adapter test asserts it; integrations/google_workspace/client.py unchanged (Q5)
- [x] #7 A re-run with the same idempotency key skips completed steps and posts each one-time message once in the new order; a person already in the channel does not fail the later invite
- [x] #8 ruff, mypy, the make checks and pytest tests --ignore=tests/smoke pass, with output recorded in the notes
- [x] #9 Every subtask, TASK-207.1 to TASK-207.4, is Done
- [ ] #10 The before and after figures are recorded in the notes: announced_after_s and the run's duration from production incident_declared events, before TASK-207.3 deploys and after TASK-207.3 and TASK-207.4 deploy (dev-workspace fallback only by ruling)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09 (TASK-207.4, layer 4 of Stack D): ACs reworded per the approved plan: #1 in seconds (Q2), #6 per Q5 (outbound-clients.md Threads already holds; no client change); coordinator ACs #9 (every subtask Done) and #10 (figures) added. #5 and #6 met by TASK-207.4; #1-#4, #7 by TASK-207.1-207.3; #8 by each slice's notes. incident_declared gains duration_s (the run) in TASK-207.4, since the later phase's step durations overlap. Open: #10. Before figure: no production declare since TASK-207.1 deployed at the 17:08 UTC read; it counts until TASK-207.3 deploys. After figure: read once TASK-207.3 and TASK-207.4 are deployed (zsh /workspace/tmp/task-207/declare-timings-read.zsh). TASK-207 closes once #10 is recorded.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-09T01:08:00Z

---

2026-12-09 (human): prioritized after end-user feedback on declare speed; Lane A, row 18.L13 in doc-11, the next row the agent plans once 18.L12's dry-run PR is open (ahead of M4b, TASK-145.10.6). Planned in full at pickup (implementation-planning; the size gate splits it into the four suggested slices, each a single PR from main). Coordination at planning: TASK-99 (To Do) also changes declare.py _once; TASK-151 (To Do) classifies expired trigger ids; TASK-145.12.5 (row 18.L11b.1) changes the list projection the list-row step calls; the Slack client is shared with the webhooks lane (connection reuse stays TASK-33's).

---
<!-- COMMENTS:END -->
