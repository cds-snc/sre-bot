---
id: TASK-131
title: >-
  Build the host authorization policy: declared permissions, central
  role-to-group configuration, decision lifetime and fail-closed IdP checks
status: To Do
assignee: []
created_date: 2026-09-25 19:43
updated_date: '2026-12-18T15:09:00Z'
labels:
  - architecture
  - security
  - identity
milestone: m-4
dependencies:
  - TASK-116
  - TASK-113
  - TASK-111
  - TASK-129
references:
  - decisions/authorization.md
  - decisions/security.md
  - decisions/people-and-accounts.md
  - https://github.com/cds-snc/sre-bot/issues/1676
priority: high
ordinal: 279000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implements decisions/authorization.md (Accepted 2026-09-25) in app/server/security/, behind the current-user contract in app/contracts/ (TASK-116).

Scope:
- Features declare permission ids with a default level (everyone, authenticated, role) through a host extension point collected at startup (TASK-113).
- The central configuration maps roles to permissions and roles to IdP group references (idp, tenant, group_id) with display labels (TASK-111).
- A permission check on the contract resolves the caller's person, then asks the IdP about only the role that permission needs: Directory members.hasMember on each of the role's groups until the first yes, cached per (person, role).
- Verdicts never outlive the expires_at of a grant in the bot's own grant record.
- Decision lifetime: 15 min by default (5–60). A privileged permission always re-checks with the IdP. Absolute ceiling of 8 h. Each decision is logged with decided_at, source and expires_at.
- IdP outage: privileged and state-changing actions are refused; non-privileged reads get a 15 min grace period with an alert and an audit entry.
- Delete the unused DIRECTORY_CACHE_TTL_SECONDS setting, or replace it with the lifetime setting.

The task-planner must decompose this under the single-PR size gate. A likely split: the contract and extension point; the role configuration; the IdP membership check and decision lifetime; moving the Backstage routes from scopes to declared permissions.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Features declare permission ids with a default level through a host extension point; an undeclared or ungranted permission is refused
- [ ] #2 Roles map to permissions and to IdP group references (idp, tenant, group_id) in typed central configuration; no feature module or settings slice names a group
- [ ] #3 An unlinked caller, including a Slack guest, reaches only everyone-level permissions
- [ ] #4 Verdicts last the configured lifetime (default 15 min); a privileged permission always re-checks with the IdP; decisions log decided_at, source and expires_at
- [ ] #5 With the IdP failing, privileged and state-changing actions are refused, and non-privileged reads are allowed only within the grace period, with an alert
- [ ] #6 Backstage routes check declared permissions; token scopes grant API access only
- [ ] #7 Full test suite, ruff, mypy and lint-imports pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-09-25 correction (authorization.md amended):
- Membership is checked with Directory members.hasMember, one role at a time: the role's groups are tried until the first yes, and the answer is cached per (person, role) for the lifetime. No Cloud Identity API and no group labels.
- Verdicts are capped by the grant's expires_at in the bot's own grant record, never by an IdP expiry field.

2026-12-07 (TASK-37.6.1 plan v2, human-approved): split into TASK-131.1 (contract, declaration hookspec, deny-by-default policy, role map with machine principals, membership port; row 22.6c) and TASK-131.2 (Directory hasMember, lifetime, IdP-outage rule, production role; row 22.6g), both taken by Lane B. Moving the Backstage access routes off scopes stays here. Interim until TASK-83: membership is checked by the IdP-asserted email.

2026-12-08 (TASK-28.5, human-approved Q1): whether the access domain refusals (SELF_APPROVAL_DENIED, APPROVER_NOT_AUTHORIZED, CANCELLATION_NOT_AUTHORIZED, DELEGATED_ACTOR_NOT_AUTHORIZED, PERMANENT_ERROR today, 400 by the problem map) become UNAUTHORIZED PERMISSION_DENIED (403) is decided when those routes move to permissions, here or in TASK-88. Permission ids follow authorization.md (lowercase dotted, root access: access.request, access.approve, ...).

2026-12-17 (TASK-83.6 implementation decisions I1-I9, human-approved) (I7): the Google tenant is named two ways: by customer id in configuration.md:21, ConfiguredSystems and people identity claims, and by primary domain in authorization.md:38 and server/security/settings.py GroupEntry.tenant; workplace-systems.md:42 calls domain names aliases. Reconcile here or record why authorization keeps the domain.

2026-12-18 (TASK-83.16 plan v2 P13, human): the authenticated level cuts over on ActorReference.person (state linked and active) once TASK-83.16's backstage_link_mode is apply in production; authorization.md:109 tolerates any authenticated user until then.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-09T19:06:00Z

---

2026-12-09 (program-scope people review): decision needed on the closing condition. AC #3 (an unlinked caller reaches only everyone-level permissions) needs callers resolved to people: Backstage through TASK-83.16, Slack through TASK-83.8, which waits on TASK-26.2. TASK-165.2 waits on this whole task. Recommendation: close TASK-131 when 131.1 and 131.2 are Done with the interim email identity tolerated in authorization.md (131.2 AC #3), and move the switch from email to a person's linked identities, with AC #3's unlinked rule, into the TASK-83 adoption steps (83.16 for HTTP, 83.8 for Slack); otherwise E4 transitively waits on the Slack runtime move.

---
<!-- COMMENTS:END -->
