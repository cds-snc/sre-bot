---
id: TASK-83.6
title: >-
  Import Slack workspace users as accounts and link SSO members through the
  IdP-asserted email
status: To Do
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T16:43:00Z'
labels:
  - identity
dependencies:
  - TASK-83.4
  - TASK-25.4
  - TASK-64
references:
  - decisions/people-and-accounts.md
  - https://github.com/cds-snc/sre-bot/issues/1630
parent_task_id: TASK-83
priority: medium
ordinal: 173000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slack accounts are keyed by (slack, team_id, user_id), with known id aliases, because a Slack user id changes when a workspace joins an Enterprise org.

Slack enforces SSO against the IdP for full members, so their profile email was set by the IdP. decisions/people-and-accounts.md (Accepted 2026-09-25) allows an sso_email link when:
- the account is a full member (not is_restricted or is_ultra_restricted) of a workspace configured as SSO-enforced;
- its email matches exactly one active identity;
- the email is in an allowed domain of a trusted IdP.
Guests and accounts that don't match stay unlinked; per-feature access policies decide what they can use (TASK-129). The link is then keyed by the Slack user id, and the email is only recorded as its evidence.

Slack users are read through an adapter in app/capabilities/people/adapters/ built on the Slack client factory (TASK-25.4), with errors classified by classify_slack_error. The job registers through the register_background_jobs hookspec as a Tier-2 job with a lease from the coordination contract.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Each Slack user in the configured workspace becomes one account keyed by team_id and user_id, with email and display name as attributes
- [ ] #2 A full member of an SSO-enforced workspace whose email matches exactly one active identity in an allowed domain gets one sso_email link with an audit event; a guest, no match or several matches stays unlinked
- [ ] #3 On a re-run, an account whose email no longer matches its linked identity is flagged for SRE and never moved to another person
- [ ] #4 Re-running the import creates no duplicate accounts, including for an id recorded as an alias
- [ ] #5 The job runs behind a setting that defaults to off and makes no writes to Slack
- [ ] #6 Slack is read only through app/capabilities/people/adapters/ using the Slack client factory; the job registers through register_background_jobs as a Tier-2 job with a lease
- [ ] #7 Full test suite, ruff and mypy pass
- [ ] #8 A bot, an app user, a Slack Connect user (is_stranger, is_external, or a team_id or enterprise id that is not a configured workspace) or an account in a workspace configuration does not mark SSO-enforced never gets an sso_email link; the marking carries SRE's dated confirmation that SSO is required for every member and members cannot change their email (people-and-accounts.md, 2026-12-09 review)
- [ ] #9 Enterprise org id changes are recorded as aliases from migration.exchange, and enterprise_user.id is preferred when present (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.3 plan D3, human): the people table has no index. Decide at planning how sso_email finds 'exactly one active identity' by email: a Directory lookup by email, or an email index on identity claims (eventually consistent, never a uniqueness check). An index ships in a terraform change merged and applied before the code that queries it, with its iam.tf /index/* line, local copy and drift test.

2026-12-17 (TASK-83.4 plan v1, human-approved): 83.4 ships link_account/unlink_account (soft removal: the claim's person_id cleared under an Expected guard, the link marked removed). This task adds homes (sk home#<kind>; the chat home on the first sso_email link), unlinked account claims (claim item without person_id) and alias claims (alias_of), the flagged state on an sso_email link, and the email lookup (index terraform-first or a Directory lookup, 83.3 D3).
<!-- SECTION:NOTES:END -->
