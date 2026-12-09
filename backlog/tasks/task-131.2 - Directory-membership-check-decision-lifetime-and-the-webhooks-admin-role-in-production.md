---
id: TASK-131.2
title: >-
  Directory membership check, decision lifetime and the webhooks.admin role in
  production
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-09T20:11:00Z'
labels:
  - security
  - authorization
  - phase-4
dependencies:
  - TASK-131.1
parent_task_id: TASK-131
priority: high
ordinal: 569000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Carved out of TASK-131 on 2026-12-07 (TASK-37.6.1 plan v2 R1, human-approved), row 22.6g. Lights /api/v1/webhooks.

Scope:
- The Google Directory members.hasMember adapter behind TASK-131.1's membership port, one role at a time, stopping at the first yes.
- Verdict cache per (identity, role) for the decision lifetime (default 15 min, 5-60, a setting); privileged permissions always re-check; absolute ceiling 8 h.
- IdP unreachable after a verdict lapses: privileged and state-changing actions refused; non-privileged reads keep the last verdict up to 15 more minutes with an alert and an audit entry.
- Interim (human, 2026-12-07, R1-D1): the identity checked is the IdP-asserted email until TASK-83 resolves people; authorization.md gains the tolerated line.
- The production [authorization] role for webhooks.admin (group reference in production configuration only).

Human step before deploy: rerun the instance upgrade job (dry run, apply, off) so every instance has an instance_ref; lower the interval in the PR that sets a mode and hold deploying merges until its report is read (TASK-204).
Production: prod. Revert: one revert closes the API again. Change notice: follow-up naming who holds webhooks.admin.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A permission check asks the IdP only for the groups of the role that permission needs and reuses the answer within the lifetime (test with a fake Directory client)
- [ ] #2 A privileged permission always re-checks; with the IdP failing, privileged and state-changing actions are refused and a non-privileged read is allowed only within the grace period (tests)
- [ ] #3 The interim email identity is recorded as tolerated in authorization.md until TASK-83 (review)
- [ ] #4 Production configuration grants webhooks.admin to one role; a caller outside it gets 403 (smoke)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-116.1 plan, human-approved, Q2): R1-D1's membership by email holds: the forwarded Backstage user token carries an email claim (the CDS sign-in resolver adds it), exposed as ActorReference.display_email. A caller without one is not a member.

2026-12-08 (TASK-131.1 built, human-approved Q2): GroupMembership in contracts/security/membership.py is the port this task's Directory adapter implements (InMemoryGroupMembership in tests/fixtures shares its behaviour tests); GroupReference.tenant is opaque there and its meaning (the Google customer id) is decided here. Permission.action (read or write, default write) and Permission.privileged (default False) are declared now: the outage grace applies to read only, privileged always re-checks. The production authorizer is built with membership=None, tagged TODO(TASK-131.2) in server/security/permissions.py. The permission is spelled webhooks.admin and the role table is [authorization.roles.<name>].

2026-12-08 (TASK-37.6.1.1 plan v1, human-approved, Q2): lighting the API makes the first WebhookAdmin state write. After it, TASK-37.6.1.4 (row 22.6e.1) can no longer be reverted alone: its revert target reads only active (incident-management.md Migration rule 1), so the rollback is fix forward, or re-enabling through the API before the revert. State it in this PR's blast radius.

2026-12-09 (plan v2, human-approved, Q1-Q7 and Q4b as recommended): coordinator of TASK-131.2.1 (row 22.6g.1, dark) and TASK-131.2.2 (row 22.6g.2, production role); the upgrade job rerun is row 22.6g.0 (TASK-37.4.1.2, created at its pickup). Approved: tenant is the tenant's primary domain; group_id the unique group id; verdict cache per task in memory, bounded, settings in seconds; a no lives denied_lifetime_seconds (60, Kubernetes precedent 30 s); a role grant also needs the identity active; source grace; the authorization_decision event is the audit entry and one ERROR event the alert; the job's off stays its own PR. Closes when both subtasks are Done.
<!-- SECTION:NOTES:END -->
