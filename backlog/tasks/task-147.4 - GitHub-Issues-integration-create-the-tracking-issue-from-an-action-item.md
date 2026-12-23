---
id: TASK-147.4
title: 'GitHub Issues integration: create the tracking issue from an action item'
status: To Do
assignee: []
created_date: 2026-10-13 14:00
updated_date: '2026-12-23T15:19:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-147.3
references:
  - https://github.com/cds-snc/sre-bot/issues/1709
parent_task_id: TASK-147
priority: medium
type: feature
ordinal: 373000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
app/integrations/github/ client on the outbound-client contract, available when its settings slice holds a tenant entry carrying the GitHub organisation (decisions/configuration.md: no GITHUB_ENABLED key; the credential read from the environment by the <SLICE>__<FIELD> rule), and a feature-owned adapter in core/adapters/ behind a role-named Protocol in core/api.py that creates an issue from an action item of either kind and stores the reference. The adapter sits in core/ rather than postmortem/adapters/ because response action items (TASK-165.4) and postmortem follow-ups both open tracking issues (decisions/incident-management.md, amended 2026-11-04); the subdomain that owns the action raises it. Repository selection and labels follow the design doc and are non-secret values in the configuration files. An issue-tracking capability comes only when a second tracker (Trello, Jira) is needed.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 An action item can create a GitHub issue and stores its reference with system and repository
- [ ] #2 The GitHub client is reached only from the adapter; import-linter keeps integrations out of the domain
- [ ] #3 The GitHub client is available only when its slice holds a tenant entry; an absent entry boots with GitHub unconfigured and no network call
- [ ] #4 The adapter lives in core/adapters/ behind a Protocol in core/api.py and works for an action item of either kind
- [ ] #5 A tracking issue for an action item of an incident that has the security flag or an embargo is never created in, nor its text sent to, a public repository; the repository's visibility is read live, and one that cannot be read counts as public
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 (human, TASK-165.1 D31): AC #5 added; the rule is recorded in decisions/incident-coordination.md by TASK-165.1.1.
<!-- SECTION:NOTES:END -->
