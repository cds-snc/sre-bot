---
id: TASK-131.2.2
title: 'Production role webhooks_admin: lights /api/v1/webhooks'
status: To Do
assignee: []
created_date: '2026-12-09T20:11:00Z'
labels:
  - security
  - authorization
  - phase-4
dependencies:
  - TASK-131.2.1
  - TASK-37.4.1.1
parent_task_id: TASK-131.2
priority: high
ordinal: 585000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.6g.2 (TASK-131.2 plan v2, human-approved 2026-12-09). Production-changing.

Scope: app/config/production.toml gains [authorization.roles.webhooks_admin] granting webhooks.admin to one Google group (by its unique id, tenant the primary domain; the human names the group in chat; the id appears in the configuration file only, never in a task or ADR). Nothing else.

Before it: row 22.6g.0, the webhook instance upgrade job rerun (dry_run, apply, off), so every instance the API lists has an instance_ref.
Blast radius: /api/v1/webhooks opens to one group; the first WebhookAdmin state writes follow, after which TASK-37.6.1.4 cannot be reverted alone (fix forward, or re-enable through the API before reverting).
Rollback: one revert closes the API again (403 for everyone). Change notice: follow-up naming the role and how membership is requested.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Production configuration grants webhooks.admin to one role with one group; a caller outside it gets 403 and a member 200 on GET /api/v1/webhooks (smoke, after deploy)
- [ ] #2 The follow-up change notice names the role and how to request it
<!-- AC:END -->
