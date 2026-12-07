---
id: TASK-28.3
title: >-
  Add the request_id correlation middleware and rename correlation_id to
  request_id
status: Done
assignee: []
created_date: 2026-09-15 19:39
updated_date: '2026-12-07T17:35:00Z'
labels:
  - infrastructure
  - phase-4
  - observability
milestone: m-4
dependencies: []
references:
  - decisions/observability.md
  - app/infrastructure/logging/context.py
  - app/server/server.py
  - https://github.com/cds-snc/sre-bot/issues/1610
parent_task_id: TASK-28
priority: high
ordinal: 210000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Carved out of TASK-28 step 1 on 2026-09-15. TASK-28 bundles four independent concerns and exceeds the single-PR size gate. Step 4 is already TASK-28.2. Steps 2 (security headers) and 3 (RFC 9457) stay in TASK-28.

Motivation (production incident 2026-09-15): one failed POST /hook/{webhook_id} produced four log records: legacy_api_endpoint_accessed (api/router.py:29), webhook_posting_error (api/v1/routes/webhooks.py:146), webhook_invocation (:154) and the uvicorn access line. Nothing linked them except timestamps and ip_address, so reconstructing a single request required a time-window search on one log stream.

Scope (decisions/observability.md "Correlation"):
- One ASGI middleware, FIRST in the stack (app/server/server.py). Accept a valid inbound traceparent or X-Request-ID, otherwise generate a UUIDv4. Silently replace malformed inbound IDs.
- Bind the ID to structlog contextvars as request_id and clear it per request, so nothing leaks between requests. Echo X-Request-ID on the response.
- Rename correlation_id to request_id in app/infrastructure/logging/context.py (bind_request_context, get_correlation_id, set_correlation_id; currently :76, :94) and its callers. Re-grep audit/event models for correlation_id and list any remaining use with an owner.

Planning doubt to verify: uvicorn emits access log records outside the ASGI app's contextvars scope, so access lines may not carry request_id even after TASK-28.2 routes them through the pipeline. Confirm empirically. If so, decide between a request-completed log event from the middleware (method, path, status, duration, request_id) and accepting uncorrelated access lines.

Out of scope: security headers and RFC 9457 problem details (TASK-28), and the logging pipeline and ProcessorFormatter (TASK-28.2).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Middleware tests cover generated, echoed (valid X-Request-ID), forwarded (valid traceparent) and malformed-replaced IDs, and every response that passes through user middleware carries X-Request-ID; the uncaught-exception 500, answered by Starlette's ServerErrorMiddleware outside it, gets the header from TASK-28's handler
- [x] #2 A log line emitted inside a route carries request_id, and request_id does not leak between sequential requests (test)
- [x] #3 The correlation middleware is first in the middleware stack (test)
- [x] #4 rg finds no correlation_id binding left in app/, or each remaining use is listed in notes with an owner
- [x] #5 The uvicorn access-line correlation question is verified empirically, with the decision recorded in notes
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
## Plan v1 (2026-12-07, row 22.6a, approved by the human the same day)

Rule: decisions/observability.md Correlation: one ASGI middleware first in the stack; accept a valid inbound traceparent or X-Request-ID, else UUIDv4; bind request_id in contextvars; echo X-Request-ID; malformed inbound ids silently replaced; never an idempotency key. No ADR gap for the middleware itself.

### Facts
- app/server/server.py adds CORSMiddleware then RequestBodyLimitMiddleware (Starlette: the last added is outermost), plus slowapi's exception handler. No correlation middleware.
- app/infrastructure/logging/context.py (bind_request_context, get/set_correlation_id, a clear helper) has no production caller: dead code. Its only importers are infrastructure/logging/__init__.py and tests/unit/infrastructure/logging/test_context.py.
- correlation_id remains in infrastructure/audit (AuditEvent field, a correlation_id-index GSI, get_by_correlation_id): owned by TASK-122's rebuild (row 22.6d), which takes request_id from TASK-191.1's shape.
- uvicorn logs the access line inside the ASGI send of http.response.start (uvicorn/protocols/http/h11_impl.py:477, httptools_impl.py:482), so it runs inside the middleware's context; logging/setup.py's foreign_pre_chain runs merge_contextvars. Expected: access lines carry request_id. AC #5 verifies it with a real uvicorn server in a test.

### Steps (TDD)
1. Tests first (tests/unit/server/test_server_request_id_binding.py): generated (UUIDv4) when no header; echoed when X-Request-ID is valid; forwarded from a valid traceparent (its trace-id); malformed replaced (bad characters, over the length cap, an all-zero trace-id, version ff); X-Request-ID wins over traceparent; every response carries X-Request-ID, including 413 from the body cap, a CORS preflight and a 500; a log line inside a route carries request_id; two sequential requests do not share it; the middleware is outermost.
2. app/server/request_id.py: a pure ASGI middleware (not BaseHTTPMiddleware, which runs the endpoint in another task and breaks contextvars and streaming). Validation is linear with no regular expression (security.md Request limits): X-Request-ID 1 to [server] request_id_max_chars characters from [A-Za-z0-9._:@-] (the @ keeps mod_unique_id-style ids, as Rails found); traceparent per W3C Trace Context (version 00 exactly 55 characters; a higher version other than ff parsed by its first 55 characters, followed by the end or a dash; 32 lowercase hex trace-id not all zero, 16 hex parent-id not all zero, 2 hex flags). Binds request_id with structlog.contextvars.bind_contextvars and resets its token when the app returns; when an exception escapes the binding is kept, so the server's traceback line in the same task carries request_id (the task's context ends with it); adds X-Request-ID to http.response.start. Lifespan and websocket scopes pass through.
3. [server] request_id_max_chars (typed setting, default 128, 16 to 255; configuration.md: bounds are settings), in the host slice and app/config/base.toml (shared hotspot: keep both sides).
4. server.py adds it last, so it is first in the stack.
5. Delete infrastructure/logging/context.py's correlation helpers and their tests and exports (no caller); the module goes if nothing remains.
6. AC #5: an integration test runs uvicorn on an ephemeral port with the app's logging, sends a request and asserts the access line's request_id equals the X-Request-ID header. If it does not hold, record the decision in notes (a request-completed event from the middleware instead).
7. observability.md: Migration drops "correlation_id naming in the old helper" and "uncorrelated HTTP logs" from the tolerated list; a Changes line. Binding request_id at the Slack transport boundary stays with TASK-28 (note there).

### Hand-offs carried in this PR (row 22.6 re-cut, plan v2 of TASK-37.6.1, human-approved 2026-12-07)
New task files 116.1, 131.1, 131.2, 28.5, 191.1, 37.6.1.1-37.6.1.3; TASK-37.6.1 retitled as the coordinator (file renamed); notes and dependencies on 116, 122, 131, 191, 194, 28, 28.3, 37.4.2.2, 37.4.3, 37.6.2, 37.8, 47 and 48.

### Blast radius and rollback
Every HTTP response gains one header and every log line inside a request gains request_id; a middleware defect would touch every request, the webhook ingress included, so the tests cover 413, preflight and 500 paths. No terraform, no SSM name, no table. One revert.

### Change notice
Developer FYI, no action: responses carry X-Request-ID (send your own to correlate); log lines inside a request carry request_id; the unused correlation_id helpers in infrastructure/logging are deleted.

### Size
About 120 production LOC added, about 140 deleted, 5 production files, plus tests and the task files.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-10-29 (TASK-156 planning): service identity (service.name, service.version, service.instance.id, deployment.environment.name) is added by a chain processor, not contextvars, so clear_contextvars() never removes it; request_id stays the only contextvars-bound correlation key (observability.md). The middleware does not bind identity fields.

2026-11-03 (from TASK-28.2's approved plan): uvicorn access lines render through the pipeline after 28.2 and are logged inside the app's send, so add a test that the request_id bound by the middleware appears on a uvicorn access line; binds no identity fields (a chain processor carries them).

2026-12-07 (TASK-37.6.1 plan v2, human-approved): taken by Lane B as row 22.6a (TASK-37.6.1.2's problem bodies and TASK-191.1's audit records carry request_id).

2026-12-07 (row 22.6a, plan v1 approved by the human): implemented.
- server/request_id.py: a pure ASGI middleware, added last in server/server.py so it is outermost. The id is a valid inbound X-Request-ID (1 to [server] request_id_max_chars characters, default 128, bounded 16 to 255, of A-Za-z0-9 . _ : @ -), else the trace-id of a valid W3C traceparent (version 00 exactly 55 characters, or a higher version other than ff parsed by its first 55 characters as the spec requires; lowercase hex; neither trace-id nor parent-id all zero), else a UUIDv4. A malformed value is replaced, never cleaned up. Validation is linear, with no regular expression.
- AC #1: tests/unit/server/test_server_request_id_binding.py covers generated, echoed, forwarded, malformed-replaced, the precedence and no duplicate header. tests/unit/server/test_server_request_id_wiring.py shows the real app's 413 (body cap), CORS preflight and 404 carry X-Request-ID. One exception: a 500 for an uncaught exception is answered by Starlette's ServerErrorMiddleware, which always sits outside user middleware, so it carries no X-Request-ID. The binding is kept when an exception escapes, so the server's traceback line still carries request_id. The header on that 500 belongs to TASK-28's uncaught-exception handler, which runs in the same task and can read the binding. Sending a 500 from this middleware would pre-empt that handler, so it does not.
- AC #2: a route's log line carries request_id (LogCapture over merge_contextvars), and sequential requests do not share it.
- AC #3: user_middleware[0] is RequestIdMiddleware.
- AC #4: the unused helpers (bind_request_context, get/set_correlation_id, clear_request_context) and their tests are deleted. What remains is correlation_id in infrastructure/audit (the AuditEvent field, the correlation_id-index GSI and get_by_correlation_id), owned by TASK-122 (row 22.6d), whose rebuild takes request_id from TASK-191.1's shape.
- AC #5: verified empirically against a real uvicorn server (tests/integration/server/test_server_uvicorn_launch_logging.py, the correlated factory). uvicorn writes the access line inside the response's send, so the access line and the route's line both carry the request_id echoed to the caller. No request-completed event is needed.
- observability.md: the tolerated list now names the remaining gaps with owners (audit, TASK-122; Slack transport binding and the uncaught 500, TASK-28), with a Changes line.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Request id middleware outermost in the host app: valid X-Request-ID, else the traceparent trace-id, else a UUIDv4; bound as request_id for every log line (uvicorn's access line included) and echoed in X-Request-ID; [server] request_id_max_chars; unused correlation_id helpers deleted; observability.md updated. Carries the TASK-37.6.1 plan v2 re-cut task files.
<!-- SECTION:FINAL_SUMMARY:END -->
