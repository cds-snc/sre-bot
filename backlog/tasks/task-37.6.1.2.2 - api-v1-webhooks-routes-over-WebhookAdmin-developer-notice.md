---
id: TASK-37.6.1.2.2
title: /api/v1/webhooks routes over WebhookAdmin (developer notice)
status: To Do
assignee: []
created_date: '2026-12-09T17:17:00Z'
updated_date: '2026-12-09T17:17:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.6.1.2.1
parent_task_id: TASK-37.6.1.2
priority: high
ordinal: 583000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 2 of TASK-37.6.1.2 (plan v2, human-approved 2026-12-09), row 22.6f.2.

Scope:
- capabilities/webhooks/entrypoints/http_admin.py, router prefix /api/v1/webhooks, tag webhook-admin, mounted through register_routes: GET list (page_size, page_token), GET one (ETag), GET observations, PATCH (fields present are the mask; If-Match required: 428 when absent, 412 when false), POST disable and enable (If-Match optional), GET deliveries (limit), POST deliveries/{id}/replay; optional reason on writes.
- Each route authenticates through the Authenticator contract and requires webhooks.admin through the Authorizer (declared by the webhooks plugin: role, write, not privileged); deny by default, so every call answers 403 until TASK-131.2. Route dependencies live in the entry point (dependency-injection.md).
- Errors through OperationFailed; one OpenAPI tag, a summary and description per route, described fields, explicit non-2xx mappings. Responses carry a strong ETag header and an etag field (AIP-154).
- The AuditCaller is built from the authenticated actor and the forwarded client address.
- The ingest router stays unmounted (its pins updated accordingly).

Production: new authenticated routes, 401 without a token and 403 with one for everyone. Blast radius: these routes only. Revert: one revert. Change notice: developer notice, no action (packet section 7.4).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Every route answers 401 without a valid token and 403 without webhooks.admin, and succeeds with it (tests per route)
- [ ] #2 PATCH answers 428 without If-Match and 412 on a stale one (tests)
- [ ] #3 The router has one OpenAPI tag, a summary and description per route, described schema fields and explicit non-2xx mappings (test + review)
- [ ] #4 No response carries a URL token (test)
- [ ] #5 Ingest is unaffected and the legacy /sre webhooks surface still works (TASK-36 pins)
- [ ] #6 The PR body carries the developer change notice (review)
- [ ] #7 After deploy, an unauthenticated GET /api/v1/webhooks in production answers 401 application/problem+json with the bare Bearer challenge, from the app and not the WAF (agent curl at the next session start)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan outline (2026-12-09, from TASK-37.6.1.2 plan v2, human-approved); written in full at pickup against the merged TASK-37.6.1.2.1.

- capabilities/webhooks/entrypoints/http_admin.py: current_actor and admin_actor dependencies (HTTPBearer(auto_error=False), DepContainer, Authenticator, Authorizer.require(actor, "webhooks.admin"), OperationFailed); get_webhook_admin via providers.build_webhook_admin; the AuditCaller from the actor and request.client.host; IfMatch.parse(header) -> RevisionMatch.from_tags; ETag strong_etag(revision_tag(revision)) on single-resource answers and an etag body field.
- Routes and statuses as plan v2: all 401, 403, 502, 503; list 400; get and observations 404; PATCH 400, 404, 409, 412, 428 (body fields present are the mask, extra fields 422; '*' honoured); disable and enable 404, 409, 412; deliveries 400, 404; replay 404, 409.
- plugin.py: register_permissions (webhooks.admin, ROLE, WRITE) and register_routes. README route table.
- Tests: authenticate (per route 401, 403, success), read, write, OpenAPI; ingest pins reworded; edge route test; TASK-36 pins unchanged.
- After deploy: the agent's curl check (AC #7) at the next session start.
<!-- SECTION:PLAN:END -->
