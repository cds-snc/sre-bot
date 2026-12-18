---
id: TASK-83.7.4
title: 'SRE link administration from Slack: /sre people'
status: To Do
assignee: []
created_date: '2026-12-18T18:49:00Z'
updated_date: '2026-12-18T19:38:00Z'
labels:
  - identity
dependencies:
  - TASK-83.7.3
references:
  - decisions/people-and-accounts.md
  - decisions/transport-slack.md
parent_task_id: TASK-83.7
priority: medium
ordinal: 657000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-83.7 plan v1 P6-P8 (approved 2026-12-18). capabilities/people/entrypoints/slack.py serves /sre people (help, flags with Keep and Remove buttons, unlinked, link, unlink) over the 83.7.3 operations, ephemeral replies, a confirmation modal showing the person before a link commits, a required reason, EN/FR. The handler resolves its Slack caller to a person through the people API (TODO(TASK-83.8): the Slack entry point takes it over) and checks people.link.manage. Production-visible: the command exists and refuses everyone until the SRE role PR (after TASK-131.2.2). Verify on the dev workspace that the bot can DM a single-channel guest.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Only a Slack caller linked to an active person granted people.link.manage can list, link, unlink or resolve; others get an ephemeral refusal (tests)
- [ ] #2 Link asks for confirmation in a modal naming the person and a reason before it commits; the outcome is ephemeral to the caller (tests)
- [ ] #3 Any test pinning the /sre command tree is updated; ruff, targeted tests and the make checks pass, and full mypy adds no error to main's baseline (28 errors in 8 files on 2026-12-18; pre-existing errors are called out, not fixed)
<!-- AC:END -->
