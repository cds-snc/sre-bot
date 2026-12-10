---
id: TASK-37.6.3
title: >-
  Per-team scope: owner teams manage their own webhooks, webhooks.admin keeps
  every instance
status: To Do
assignee: []
created_date: '2026-12-10T14:59:00Z'
labels:
  - security
  - authorization
  - webhooks
dependencies:
  - TASK-37.6.1
references:
  - decisions/webhooks.md
  - decisions/authorization.md
parent_task_id: TASK-37.6
priority: medium
ordinal: 587000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.6h. Approved by the human 2026-12-10, closing the gap TASK-37.6.1 plan v2 R11 left (per-team scope deferred until teams are modelled, no task).

Today /api/v1/webhooks requires webhooks.admin, one global role held by one group, and product teams self-serve only through the legacy Slack create, which TASK-37.6.2 deletes. TASK-37.6.2 waits this task so that deletion never removes self-service.

Scope (owner-scoped access over the global admin role, as Backstage conditional decisions with isEntityOwner and OWASP API1:2023 object-level checks):
- A second permission, granted broadly, beside webhooks.admin, which keeps every instance.
- WebhookAdmin's object-level check (authorization.md: object-level checks live in the feature's service): a caller acts on an instance only when they belong to its owner team; listings are filtered to the caller's teams; a create names one of the caller's teams as owner; a transfer needs webhooks.admin or membership of both teams.
- The developer change notice for teams.

Decided at planning: how team membership is resolved. Options: the owner team identified by its IdP group (membership through the Directory adapter and verdict cache TASK-131.2.1 built, nested groups included), which would drop the wait on TASK-165.1; or the catalogue's team identifier (doc-15 D33, TASK-165.1). The Backstage token carries no ownership claims, so the bot resolves membership itself. Interim widening of webhooks.admin to other teams' groups is not the route: it grants every instance.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A caller who holds only the owner-scoped permission lists, reads and changes only instances their team owns, and gets 404 or 403 on another team's instance (tests)
- [ ] #2 A holder of webhooks.admin keeps every operation on every instance (tests)
- [ ] #3 A create or transfer names an owner team the caller belongs to, unless the caller holds webhooks.admin (tests)
- [ ] #4 webhooks.md and authorization.md state the owner-scoped rule and how team membership is resolved (review)
- [ ] #5 The developer change notice tells teams how to manage their own webhooks (review)
<!-- AC:END -->
