---
id: TASK-37.6.1.2.2
title: /api/v1/webhooks routes over WebhookAdmin (developer notice)
status: Done
assignee: []
created_date: '2026-12-09T17:17:00Z'
updated_date: '2026-12-09T22:01:00Z'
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
- [x] #1 Every route answers 401 without a valid token and 403 without webhooks.admin, and succeeds with it (tests per route)
- [x] #2 PATCH answers 428 without If-Match and 412 on a stale one (tests)
- [x] #3 The router has one OpenAPI tag, a summary and description per route, described schema fields and explicit non-2xx mappings (test + review)
- [x] #4 No response carries a URL token (test)
- [x] #5 Ingest is unaffected and the legacy /sre webhooks surface still works (TASK-36 pins)
- [x] #6 The PR body carries the developer change notice (review)
- [x] #7 After deploy, an unauthenticated GET /api/v1/webhooks in production answers 401 application/problem+json with the bare Bearer challenge, from the app and not the WAF (agent curl at the next session start)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (2026-12-09, written in full at pickup from the outline and TASK-37.6.1.2 plan v2, human-approved; no departure from v2). Built on TASK-37.6.1.2.1's branch while its review is pending (stacked, human decision 2026-12-09).

1. capabilities/webhooks/entrypoints/http_admin.py (new)
- Dependencies: current_actor (HTTPBearer(auto_error=False), svcs DepContainer, Authenticator; no credential is CREDENTIALS_MISSING, a refusal is the Authenticator's result, each raised as OperationFailed) and admin_actor (Authorizer.require(actor, "webhooks.admin"), a denial raised as OperationFailed), as the reference dependencies in tests/unit/server/test_server_security_contract_route.py. get_webhook_admin builds the service through providers.build_webhook_admin. audit_caller builds the AuditCaller from admin_actor, surface api and request.client.host.
- Router: prefix /api/v1/webhooks, one tag webhook-admin; a summary and description per route; responses= from contracts.http.problem_responses: 401, 403, 502, 503 on every route, plus list 400; get and observations 404; PATCH 400, 404, 409, 412, 428; disable and enable 404, 409, 412; deliveries 400, 404; replay 404, 409. 422 stays FastAPI's own.
- Routes: GET "" (page_size, page_token), GET /{instance_ref} (ETag), GET /{instance_ref}/observations, PATCH /{instance_ref} (If-Match required: absent passes None and the service answers PRECONDITION_REQUIRED 428; false is 412; '*' honoured), POST /{instance_ref}/disable and /enable (If-Match optional), GET /{instance_ref}/deliveries (limit), POST /{instance_ref}/deliveries/{delivery_id}/replay.
- If-Match: every header line joined, IfMatch.parse, then RevisionMatch.from_tags(tags, any_revision=any). ETag header strong_etag(revision_tag(revision)) on every single-instance 2xx, and the same value in an etag body field (AIP-154).
- Schemas (Pydantic, the HTTP boundary only, every field described): InstanceResponse, InstanceListResponse, ObservationsResponse, DeliveryResponse, DeliveryListResponse, InstanceUpdateRequest (extra fields 422; the fields present, reason aside, are the mask; none present is 400; an owner the domain refuses is 400; lists are never null), WriteRequest (optional reason) as the optional body of disable, enable and replay.
- Errors: a failed result is raised as OperationFailed; a registered code's message is the 4xx detail; an unregistered code (the record store's read limit) gets no detail.
2. plugin.py: register_permissions (Permission webhooks.admin, ROLE, WRITE, not privileged) and register_routes (includes the admin router only; the ingest router stays unmounted).
3. README: the control plane line names the routes, the permission and the 403-until-TASK-131.2 state.
4. Tests (app/tests/unit/capabilities/webhooks):
- test_webhooks_admin_routes_authenticate.py: per route 401 without a token (bare Bearer challenge), 401 on a refused token, 403 with a valid token and the default authorizer (deny by default), success with webhooks.admin granted.
- test_webhooks_admin_routes_read.py: list paging and 400, get with ETag and etag, 404, observations, deliveries and 400, no URL token in any body (AC #4).
- test_webhooks_admin_routes_write.py: PATCH 428 absent, 412 stale, 412 weak or never issued, '*' honoured, mask from present fields, 400 empty mask or invalid owner, 422 extra field, ETag on success; disable and enable with and without If-Match, 412, 404; replay 200, 404, 409; audit caller carries the actor and the client address.
- test_webhooks_admin_routes_openapi.py: one tag, summary and description per route, every schema field described, the documented non-2xx statuses, the bearer scheme.
- Ingest pins reworded: the plugin mounts the admin router only, never the /hook ingress or the sweeper. The edge allow-list test covers the new routes as authenticated with no change. TASK-36 pins unchanged.
5. Gates: ruff and targeted tests during; mypy then pytest once at the end; the five make checks and check-task-references.
6. After deploy (AC #7): the agent curls GET /api/v1/webhooks with no token at the next session start: 401, application/problem+json, WWW-Authenticate Bearer.

Production: new authenticated routes, 401 without a token, 403 with one for everyone until TASK-131.2. Blast radius: these routes only. Rollback: one revert. Developer notice, no action.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09 implemented on the stacked branch (base: TASK-37.6.1.2.1's branch at 7d4e3634).
- AC #1: test_webhooks_admin_routes_authenticate.py, 8 routes x 4 cases: no token 401 bare Bearer, refused token 401 invalid_token, 403 under the host Authorizer with no role (deny by default, nothing written or audited), success with webhooks.admin granted.
- AC #2: test_webhooks_admin_routes_write.py: 428 without If-Match; 412 for stale, weak, non-canonical, never-issued and malformed tags; a list and '*' honoured; If-Match header lines read as one list.
- AC #3: test_webhooks_admin_routes_openapi.py: one tag webhook-admin, summary and description per operation, bearer scheme, documented problem statuses per route, If-Match and ETag headers, every schema property described.
- AC #4: test_no_read_answer_carries_the_url_token; the record never holds the token.
- AC #5: the ingest pins reworded (the plugin mounts only /api/v1/webhooks paths, never imports the ingress or the sweeper); legacy_surface pins pass unchanged; the edge allow-list probe sees all 8 routes as authenticated.
- AC #6: the change notice is in the PR body (developer notice, no action).
- Import contract (p): the plugin now imports entrypoints.http_admin, which reaches providers and the Slack adapter. The one edge plugin -> entrypoints.http_admin is ignored by review (unmatched alerting error); the plugin's other imports and the core stay checked. The ADR's core (domain, content, service, protocols) is unchanged.
- Open: AC #7, the agent's unauthenticated curl of GET /api/v1/webhooks in production after deploy (401, application/problem+json, WWW-Authenticate Bearer). The task stays In Progress until then.
- Gates: ruff clean; five make checks and check-task-references OK; mypy 28 baseline errors in 8 untouched legacy modules files, none in changed files; pytest: first run 1 failed (the new ignore lacked unmatched_ignore_imports_alerting = error), fixed, rerun below.

Gates, final: pytest tests --ignore=tests/smoke: 9832 passed (rerun after the alerting fix).

2026-12-09 review fixes (after #1959 merged and the branch was rebased onto main): CodeQL py/polynomial-redos (2 high, contracts/http/conditional.py, reached from the If-Match header these routes read): IfMatch.parse now reads each list element by hand (whitespace skipped in a loop, the closing quote found with str.find, the tag checked by one character class), same results; tests pin long whitespace runs. Copilot (http_admin.py _fail): a registered NOT_FOUND refusal now keeps its caller-safe message as the 404 detail (no such instance, no such delivery); route tests assert it. AC #7 still waits on the deploy.

2026-12-09 21:57 UTC AC #7 (agent, read-only, after #1961 deployed: /version d92b75b4): an unauthenticated GET /api/v1/webhooks in production answered 401, Content-Type application/problem+json, WWW-Authenticate: Bearer, server uvicorn (the app, not the WAF). Before the merge, 30 days of WAF and app access logs held 0 requests to /api/v1/webhooks.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Eight /api/v1/webhooks routes over WebhookAdmin, mounted by the webhooks plugin, declaring webhooks.admin; every caller gets 401 without a token and 403 with one until a role grants the permission (TASK-131.2.2). If-Match is read without a backtracking pattern; 404s keep their detail. Verified in production after the deploy (AC #7).
<!-- SECTION:FINAL_SUMMARY:END -->
