---
id: TASK-207.3
title: >-
  Declare early phase: announcement and the declarer's and groups' invite right
  after the channel
status: Done
assignee: []
created_date: '2026-12-09T14:26:00Z'
updated_date: '2026-12-09T19:49:00Z'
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
- [x] #1 decisions/incident-management.md Declare paragraph is amended with a dated Changes line: after the record and the binding come the announcement and the declarer's and groups' invite, then the on-call lookup, report, video call, set-up, links and messages, the on-call people's invite and the list row; invites in two calls, each account once; the later phase stays in the listener until TASK-34 and TASK-165.2 moves it to the queue
- [x] #2 A test with an ordering recorder over the in-memory fakes shows the announcement posted and the declarer invited before any schedule, report or video call; a failed channel create still writes the record and posts nothing
- [x] #3 A re-run with the same idempotency key skips completed steps and posts each one-time message once in the new order; an on-call person already in the channel does not fail the later invite
- [x] #4 TASK-165.2 and TASK-34 carry a comment naming the declare's later phase as a queue consumer
- [x] #5 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass, with output recorded in the notes
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (approved 2026-12-09 with TASK-207, Q4 (a); tmp/task-207/plan.md slice 207.3). Built as layer 3 of Stack D above #1954 and #1955 (human, 2026-12-09).
1. Tests first (run test file): an ordering recorder over the in-memory fakes (one shared log: posts, invites, schedule lookup, report copy, Meet create, progress) shows the announcement, the declarer's and groups' invite and joined before the schedule, report and video call; an on-call person invited early through a group is not invited again (the second call carries only the rest); a failed channel create writes the record and posts nothing; a rerun keeps invites done, each account once; the security and policy test's expected invite order becomes declarer and groups first.
2. declare.py: _Steps.early(progress) (announcement via _once with announced_after_s, _invite_declarer_and_groups, progress.joined); in_conversation keeps today's set-up and posts without the announcement and calls _invite_on_call (accounts not invited early, no call when none); _combined merges each stage over both parts (first failure, else done, else the later skip); _Clock adds a step lapped or timed twice; TODO(TASK-165.2) on the later part.
3. decisions/incident-management.md Declare: the order, invites in two calls, the Q4 sentence; dated Changes line.
4. Comments on TASK-165.2 and TASK-34.
5. Gates.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09, layer 3 of Stack D (branch task-207.3-declare-early-phase on 207.2's layer, which sits on #1954 0766e661; main 0522bbf4).
- AC #1: decisions/incident-management.md Declare: after the record and the binding, the announcement and the declarer's and groups' invite; then the on-call lookup, report, video call, set-up, links and messages, the on-call people's invite and the list row; invites in two calls, each account once across both; the later part stays in the listener until TASK-34 and TASK-165.2 moves it to the queue; 2026-12-09 Changes line.
- AC #2: test_the_announcement_and_the_declarer_and_groups_invite_come_before_the_on_call_lookup_report_and_video_call (log starts: announcement post, invite (declarer, security member), joined, schedule lookup); test_a_failed_channel_create_writes_the_record_and_posts_nothing.
- AC #3: test_a_rerun_with_the_same_key_fills_what_is_missing_and_posts_nothing_twice (posts once, invites done, each account once); test_an_on_call_person_invited_early_through_a_group_is_not_invited_again. Not verifiable on Slack's pages: force=true with one member already in returns ok for the others (today's retries already hit it; the split makes it rarer).
- AC #4: TASK-165.2 and TASK-34 commented.
- AC #5: ruff check . (All checks passed); ruff format --check . (1524 files already formatted); the eleven checks OK (lint-imports 17 kept, 0 broken); mypy (flock): Found 28 errors in 8 files (checked 564 source files), the main baseline, none in a touched file; pytest tests --ignore=tests/smoke (flock, 15:32-15:37 UTC): 9637 passed, 11 warnings in 318.89s.
- incident_declared keeps its fields: messages_duration_s and invites_duration_s add both parts; announced_after_s shows the gain.
- Changed expectation: test_a_security_incident_with_policy_help_invites_both_groups_without_duplicates now expects declarer, groups, then on-call (the new invite order).

2026-12-09, replayed onto 207.2's review commit (Copilot on #1955): the early invite tells the progress only when the invite call succeeded; a failed early invite leaves its accounts uninvited, so the second call still invites the on-call people among them (test_an_early_invite_that_failed_leaves_the_on_call_people_to_the_second_invite). Gates rerun on this tree, below.

Gates on the replayed tree (layer 3 over 207.2's review commit cc7f29a8): ruff check . (All checks passed); ruff format (1524 files unchanged); the eleven checks OK (lint-imports 17 kept, 0 broken); mypy (flock): Found 28 errors in 8 files (checked 564 source files), the main baseline, none in a touched file; pytest tests --ignore=tests/smoke (flock, 15:44-15:49 UTC): 9641 passed, 11 warnings in 306.81s.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The declare announces the incident and invites the declarer and the configured groups right after the channel and its binding, then tells the caller (the modal switches to the channel link); the on-call lookup, report, video call, set-up, posts and the on-call people's invite follow. incident-management.md Declare amended (two invite calls; the later part waits for the queue, TASK-34/TASK-165.2). Gates green (pytest 9641 on the replayed tree, mypy 28/8 baseline).
<!-- SECTION:FINAL_SUMMARY:END -->
