---
id: TASK-131.1
title: >-
  Permission contract: declared permissions, deny-by-default policy, role map,
  membership port (dark)
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
labels:
  - security
  - authorization
  - phase-4
dependencies:
  - TASK-116.1
parent_task_id: TASK-131
priority: high
ordinal: 568000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Carved out of TASK-131 on 2026-12-07 (TASK-37.6.1 plan v2 R1, human-approved), row 22.6c, one PR with TASK-28.5 under the dark-slices exception.

Scope:
- A register_permissions host hookspec (plugins.md: collected by the host), declaring permission ids with a default level (everyone, authenticated, role); a malformed or duplicate id fails boot naming the plugin.
- An Authorizer Protocol in app/contracts/security/: require(actor, permission_id) -> OperationResult; undeclared or ungranted is refused (403), deny by default.
- Typed [authorization] settings: roles map to permissions and to IdP group references (idp, tenant, group_id, label) and to machine-principal references (issuer, subject) for TASK-194.
- A membership Protocol (is this identity in any of these groups) with an in-memory fake; no production adapter (TASK-131.2), so in production no role permission is granted.
- Each decision logged with decided_at, source and expires_at (authorization.md); denials go to the security audit logger (observability.md), once.
- authorization.md: roles may bind machine principals; Migration names TASK-131 only (governance.md).

Out of scope: the Directory adapter, decision lifetime cache and IdP-outage rule (TASK-131.2); moving the Backstage access routes off scopes (TASK-131 remainder).
Production: dark (nothing declares a permission). Revert: one revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Plugins declare permission ids with a level through the register_permissions hookspec at startup; a duplicate or malformed id fails boot naming the plugin (test)
- [ ] #2 Authorizer.require refuses an undeclared permission, an ungranted one and an unauthenticated caller for a non-everyone permission (tests)
- [ ] #3 Roles map to IdP group references and machine-principal references in typed [authorization] settings; no feature module names a group (test + grep)
- [ ] #4 Each decision is logged with decided_at, source and expires_at, and a denial is logged once (test)
- [ ] #5 authorization.md records machine-principal bindings (review)
<!-- AC:END -->
