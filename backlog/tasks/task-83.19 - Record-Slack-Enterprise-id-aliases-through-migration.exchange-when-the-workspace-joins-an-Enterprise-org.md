---
id: TASK-83.19
title: >-
  Record Slack Enterprise id aliases through migration.exchange when the
  workspace joins an Enterprise org
status: To Do
assignee: []
created_date: '2026-12-17T20:21:00Z'
updated_date: '2026-12-17T21:41:00Z'
labels:
  - identity
dependencies:
  - TASK-83.6
references:
  - decisions/people-and-accounts.md
parent_task_id: TASK-83
priority: low
ordinal: 652000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Triggered when the configured Slack workspace joins an Enterprise org. Until then TASK-83.6 stops its import with no writes when listed users carry Enterprise ids and no enterprise id is configured (TASK-83.6 plan D2, D3).

A Slack user id changes when a workspace joins an Enterprise org; the org-wide id (enterprise_user.id) is preferred and the old local ids map to it through migration.exchange (docs.slack.dev/reference/methods/migration.exchange: up to 400 ids per call, Tier 2, returns not_enterprise_team on a non-migrated workspace). decisions/people-and-accounts.md:47 keeps known id aliases. This task records the old local id of each account as an alias claim (alias_of) so stored references and the chat actor key resolve to the same account, moves the configured tenant to the enterprise id, and checks the further scope migration.exchange needs against the live scope list (in chat only). It also weighs the Enterprise Audit Logs API SSO events (pref.sso_setting_changed) as a tripwire for the sso_email source confirmation (TASK-83.6 D6); they need an Enterprise plan and an org-owner token.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Each account imported before the migration gains an alias claim for its old local id, and a re-run creates no duplicate account for either id
- [ ] #2 The import and the chat actor key resolve an old local id and the org-wide id to the same account and person
- [ ] #3 The migration.exchange call reads only, and runs behind a setting that defaults to off
- [ ] #4 The task records whether the Enterprise Audit Logs SSO events are adopted as a tripwire for the sso_email source confirmation, with the scope and token they need
- [ ] #5 Full test suite, ruff and mypy pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (#2044 review): with an Enterprise org configured the Slack import accepts every member of the org, the account tenant being the org; a member's team_id can name another workspace of the org. Decide here whether to narrow it to the bot's workspace (enterprise_user.teams) before an Enterprise org is configured.
<!-- SECTION:NOTES:END -->
