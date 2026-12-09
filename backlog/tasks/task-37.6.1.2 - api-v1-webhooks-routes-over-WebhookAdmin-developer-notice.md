---
id: TASK-37.6.1.2
title: /api/v1/webhooks routes over WebhookAdmin (developer notice)
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-08T21:54:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.6.1.1
parent_task_id: TASK-37.6.1
priority: high
ordinal: 573000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 2 of TASK-37.6.1 (plan v2, human-approved 2026-12-07), row 22.6f.

Scope:
- entrypoints/http.py admin router via register_routes: GET list, GET one (ETag), GET observations, PATCH (If-Match required: 412, 428), POST disable and enable (If-Match optional), GET deliveries, POST replay.
- Each route authenticates through the TASK-116.1 contract and requires webhooks.admin through TASK-131.1 (declared by the webhooks plugin); deny by default. Until TASK-131.2 every call answers 403.
- Errors through TASK-28.5's OperationFailed; one OpenAPI tag, summary and description per route, described fields, explicit non-2xx mappings.
- The ingest router stays unmounted (test updated accordingly).

Production: new authenticated routes, 403 for everyone. Revert: one revert. Change notice: developer notice, no action (packet section 7.4).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Every route answers 401 without a valid token and 403 without webhooks.admin, and succeeds with it (tests per route)
- [ ] #2 PATCH answers 428 without If-Match and 412 on a stale one (tests)
- [ ] #3 The router has one OpenAPI tag, a summary and description per route, described schema fields and explicit non-2xx mappings (test + review)
- [ ] #4 No response carries a URL token (test)
- [ ] #5 Ingest is unaffected and the legacy /sre webhooks surface still works (TASK-36 pins)
- [ ] #6 The PR body carries the developer change notice (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 (TASK-131.1, TASK-28.5): routes follow the reference dependencies in tests/unit/server/test_server_security_contract_route.py: Authenticator, then Authorizer.require(actor, "webhooks.admin"), each refusal raised as OperationFailed; responses= from contracts.http.problem_responses(401, 403, ...). webhooks.admin is declared write, so an admin read also fails closed in an IdP outage unless a webhooks.read is split (not proposed).

2026-12-08 (TASK-37.6.1.1 plan v1, human-approved): the routes build an AuditCaller (actor from the Authenticator, surface api, source address from request.client) for every WebhookAdmin call; request_id comes from the bound contextvars. The ETag is an opaque form of revision; If-Match is required on PATCH (412 on a mismatch, 428 when missing) and optional on disable, enable and replay. An unreadable record (unknown state, auth_tier or protocol) is listed with unreadable set; writes to it are refused.
<!-- SECTION:NOTES:END -->
