---
id: TASK-207.3
title: >-
  Declare early phase: announcement and the declarer's and groups' invite right
  after the channel
status: To Do
assignee: []
created_date: '2026-12-09T14:26:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-207.2
references:
  - decisions/incident-management.md
  - app/features/incident/response/service/declare.py
parent_task_id: TASK-207
priority: high
ordinal: 580000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 3 of TASK-207 (row 18.L13). The record stays first and the commit point. New order: record -> conversation and binding -> announcement (via _once) and one invite of the declarer and the configured groups (security, policy help, Notify) -> DeclareProgress.joined -> on-call lookup -> report -> video call -> topic, purpose, canvas, links and posts as today -> invite of the on-call people not invited yet -> on-call notice -> next steps -> list row. The announcement text needs only the record and the channel. Retry semantics unchanged: a step whose reference is set is skipped, each one-time message is posted once through _once, the invite tolerates members already in the channel. Declared.invites is the first failure of both invites.

decisions/incident-management.md Declare paragraph amended (dated Changes line): the new order; invites in two calls, each account once across both; Q4 (a) (human 2026-12-09): transport-slack.md's few-seconds-to-queue rule is met by the early phase; the later phase stays in the listener until the queue exists (TASK-34), and TASK-165.2 (doc-15 E4) moves it onto the queue (request-only inputs such as policy help are used in the early phase, so the later phase needs only the record, the placement and the declarer).

Coordination: TASK-99 changes _once's body (both kept on rebase); the Changes line rebases on #1938/#1951 if they merge first (both kept); TASK-145.12.5 changes the projection, not the call. User announcement with the before and after figures from TASK-207.1's fields. Contributor change notice.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 decisions/incident-management.md Declare paragraph is amended with a dated Changes line: after the record and the binding come the announcement and the declarer's and groups' invite, then the on-call lookup, report, video call, set-up, links and messages, the on-call people's invite and the list row; invites in two calls, each account once; the later phase stays in the listener until TASK-34 and TASK-165.2 moves it to the queue
- [ ] #2 A test with an ordering recorder over the in-memory fakes shows the announcement posted and the declarer invited before any schedule, report or video call; a failed channel create still writes the record and posts nothing
- [ ] #3 A re-run with the same idempotency key skips completed steps and posts each one-time message once in the new order; an on-call person already in the channel does not fail the later invite
- [ ] #4 TASK-165.2 and TASK-34 carry a comment naming the declare's later phase as a queue consumer
- [ ] #5 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass, with output recorded in the notes
<!-- AC:END -->
