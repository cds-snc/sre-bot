---
id: TASK-231
title: >-
  Shared operator notice: tell the bot's administrators in Slack once about a
  fault an operator can fix
status: To Do
assignee: []
created_date: '2026-12-17T18:45:00Z'
updated_date: '2026-12-18T20:27:00Z'
labels:
  - observability
dependencies:
  - TASK-83.5
ordinal: 651000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Scheduled jobs meet faults that an operator fixes with a configuration change: the oncall handover post refused by Slack, the people import's mass-deactivation guard (TASK-83.5 P4/P5). The 2026-12-17 ruling (TASK-221.4.2 K15) says such faults are announced once in Slack, mentioning the administrators' user group, not left in production logs. Oncall built its own notice ([oncall] failure_notice_channel, failure_notice_group, its Slack poster). This task builds one shared operator-notice port that any capability or feature calls with a notice key and counts-only content, with one setting pair (channel id, user group id; empty logs only) and a claimed send so two replicas never post twice, and moves oncall's notice and the people import guard onto it. The chat surface stays an optional binding: with no Slack configured, the notice is a WARNING log only.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 One notice port in the bottom capability layer (or contracts) with an in-memory fake; callers pass a notice key and ids or counts, never personal data
- [ ] #2 One settings pair names the channel and the user group; empty means WARNING log only
- [ ] #3 A notice key is sent once per occurrence across replicas (claimed through the coordination contract)
- [ ] #4 Oncall's handover failure notice and the people import's deactivation guard both use it; oncall's own failure_notice settings are deleted with their callers
- [ ] #5 observability.md records the operator-notice rule
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.6 plan v2, human-approved): further notice sources: new flagged sso_email links (once per flag), the Slack import's deactivation guard, and an sso_email source past its reconfirm date.

2026-12-17 (TASK-83.20 J4): a configured non-human group the Google import cannot read or find fails the run and logs people_google_import_failed at ERROR; the shared operator notice should announce it once in the SRE ops channel.

2026-12-18 (TASK-83.7.2 J6, human): the people link notice job is a third caller: a fault of the bot's own Slack token (invalid_auth, missing_scope, account_inactive, ...) stops its run and logs people_link_notice_run at ERROR with stopped=operator_fault and slack_error; TODO(TASK-231) in capabilities/people/entrypoints/link_notice_job.py marks where the shared operator notice replaces that log.
<!-- SECTION:NOTES:END -->
