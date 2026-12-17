---
id: TASK-131.1
title: >-
  Permission contract: declared permissions, deny-by-default policy, role map,
  membership port (dark)
status: Done
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-08T16:45:00Z'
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
- [x] #1 Plugins declare permission ids with a level through the register_permissions hookspec at startup; a duplicate or malformed id fails boot naming the plugin (test)
- [x] #2 Authorizer.require refuses an undeclared permission, an ungranted one and an unauthenticated caller for a non-everyone permission (tests)
- [x] #3 Roles map to IdP group references and machine-principal references in typed [authorization] settings; no feature module names a group (test + grep)
- [x] #4 Each decision is logged with decided_at, source and expires_at, and a denial is logged once (test)
- [x] #5 authorization.md records machine-principal bindings (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, human-approved 2026-12-08 (Q1-Q4). One dark PR with TASK-28.5 (row 22.6c) under the dark-slices exception: about 600 production lines over two subsystems, no consumer until rows 22.6e and 22.6f.

1. contracts/security/permissions.py: PermissionLevel (everyone, authenticated, role), PermissionAction (read, write), Permission (frozen: id, level, action default write, privileged default False). Id grammar: lowercase dotted segments, at least two, at most 100 characters, naming an action on a resource; never a scope or a level. The first segment is the first segment of the declaring plugin's entry-point name.
2. contracts/security/authorizer.py: Authorizer Protocol, async require(actor | None, permission_id) -> OperationResult[None]. Refusals: UNAUTHORIZED CREDENTIALS_MISSING (no actor, level above everyone), UNAUTHORIZED PERMISSION_DENIED (undeclared or ungranted), TRANSIENT_ERROR when membership could not be read and no role granted.
3. contracts/security/membership.py: IdentityProviderKind (google), GroupReference (idp, tenant, group_id, label), GroupMembership Protocol, is_member(actor, groups) -> OperationResult[bool].
4. register_permissions host hookspec in FeatureLifecycleSpecs; server/security/permissions.py collects it per plugin after resolve_plugin_requirements: grammar, namespace, identical declarations of one root merged, differing ones fail boot naming both plugins (CRITICAL plugin_boot_failed). A role naming an id no enabled plugin declared logs one WARNING and grants nothing.
5. server/security/settings.py: the [authorization] host slice, roles keyed by name with permissions, groups and machine_principals (issuer, subject, label); duplicates refused naming the key. base.toml declares the table with no role.
6. server/security/authorizer.py: HostAuthorizer. everyone: anyone; authenticated: a user actor (machine actors only through roles); role: machine actors by (issuer, subject), user actors through membership, first yes wins. Production builds it without membership (TODO(TASK-131.2)), so no group matches.
7. One authorization_decision event per decision on the security_audit logger: permission, outcome, reason, level, role, actor kind, issuer and subject (never the email), decided_at, source checked, expires_at = decided_at. A denial is logged there only.
8. Lifespan registers the Authorizer; tests/fixtures gain StaticAuthorizer (deny by default, in build_fake_service_registry) and InMemoryGroupMembership; import-linter contract: features and capabilities never import contracts.security.membership.
9. ADRs: authorization.md, plugins.md, lifecycle.md, observability.md, dependency-injection.md, security.md, webhooks.md and managed-content.md (webhooks:admin becomes webhooks.admin).
Rollback: one revert; no terraform, IAM, SSM or environment name.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 implemented (plan v2). Built: contracts/security permissions.py (Permission, PermissionLevel, PermissionAction, id grammar), authorizer.py (Authorizer), membership.py (GroupMembership port, GroupReference, IdentityProviderKind); register_permissions host hookspec; server/plugins/permissions.py collects it (pluggy stays confined to server/plugins), server/security/settings.py the [authorization] slice (base.toml: no role), server/security/authorizer.py HostAuthorizer with the authorization_decision event on the security_audit logger, server/security/permissions.py registers it in the lifespan after the requirements with membership=None (TODO(TASK-131.2)). Fixtures: StaticAuthorizer (deny by default, in build_fake_service_registry), InMemoryGroupMembership. Import-linter contract (q). AC #3 grep: rg 'GroupReference|GroupEntry|contracts.security.membership' features capabilities packages finds nothing. ADRs: authorization.md, plugins.md, lifecycle.md, observability.md, dependency-injection.md, webhooks.md, managed-content.md; webhooks:admin renamed in 7 task files. Gates: ruff clean; make check-import-contracts (17 kept), settings-key-ownership, package-shape, test-seams, task-references OK; mypy 30 errors in 9 untouched files (the baseline #1941 reported); pytest 9590 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Permission contract (dark): register_permissions host hookspec with the dotted id format and per-namespace declarations, Authorizer deny by default (everyone, authenticated users, roles through groups or machine principals), [authorization] roles slice, GroupMembership port with an in-memory fake and no production adapter (TASK-131.2), one authorization_decision event per decision on the security_audit logger, import-linter contract (q).
<!-- SECTION:FINAL_SUMMARY:END -->
