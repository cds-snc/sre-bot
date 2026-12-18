---
id: TASK-232
title: >-
  One structured access event per HTTP request with OpenTelemetry fields and a
  duration, replacing uvicorn's text access line
status: Done
assignee: []
created_date: '2026-12-18T00:00:00Z'
updated_date: '2026-12-18T00:11:00Z'
labels:
  - observability
  - logging
dependencies: []
priority: medium
ordinal: 653000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
uvicorn writes its access line as Apache-style text (`23.237.106.198:0 - "GET / HTTP/1.1" 200`), and the logging pipeline renders that text as the `event` of a JSON line. As a result:
- Fields can't be queried.
- No alarm can match a status.
- There is no duration and no route.
- The caller's address sits in free text.
The `:0` comes from the load balancer's `X-Forwarded-For`, which carries no port.

This task replaces that line with one `http_request_completed` event per HTTP request. A pure ASGI middleware in app/server/ logs it, second in the stack after the request id, with flat dotted OpenTelemetry HTTP field names (decisions/observability.md: field names follow OTel). Only `uvicorn.access` is turned off. Liveness classification and URL-credential redaction move from the logging filters into the middleware, and their rules are unchanged.

Decisions L1-L13 were approved by the human on 2026-12-17, after a program-scope assessment of all ADRs, doc-11, doc-14, the TASK-168 packet and both lanes' tasks.

Sources:
- OTel HTTP server span attributes (Stable): https://opentelemetry.io/docs/specs/semconv/http/http-spans/
- Duration metric: https://opentelemetry.io/docs/specs/semconv/http/http-metrics/
- Starlette middleware (ServerErrorMiddleware is outermost): https://starlette.dev/middleware/
- CloudWatch dotted JSON keys `$.['a.b']`: https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/FilterAndPatternSyntax.html
- OPC on IP addresses as personal information: https://www.priv.gc.ca/en/privacy-topics/privacy-laws-in-canada/the-personal-information-protection-and-electronic-documents-act-pipeda/pipeda-compliance-help/pipeda-interpretation-bulletins/interpretations_02/
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Every HTTP request logs exactly one http_request_completed event with: http.request.method (_OTHER plus http.request.method_original outside RFC 9110 + PATCH), url.scheme, url.path, url.query (only when present), http.route (matched template, only when a route matched), http.response.status_code (JSON number), client.address (forwarded caller, no port), network.protocol.version, user_agent.original (capped at [logging] user_agent_max_chars), http_request_duration_s (float seconds, until the last body chunk), and request_id
- [x] #2 An unhandled exception logs status 500 at INFO with error.type (the exception class) and no traceback, then re-raises; a client gone before the response starts logs the event without a status
- [x] #3 An exact liveness hit (GET /version or /health, 200, no query string) logs at DEBUG; every other request on those paths logs at INFO
- [x] #4 A path under [logging] redacted_route_templates logs url.path as the template and url.query with keys kept and values empty; the OTel signature query keys (X-Amz-Signature, X-Amz-Credential, X-Amz-Security-Token, AWSAccessKeyId, Signature, sig, X-Goog-Signature) log their values as REDACTED on any path; /hook requests keep http.route, client.address and the status (TASK-217.3)
- [x] #5 uvicorn.access has no handler and does not propagate, so uvicorn writes no access line under any launch; the other uvicorn loggers still propagate
- [x] #6 The access filters (LivenessAccessFilter, RedactedPathAccessFilter), their tests and anything only serving uvicorn's access record are deleted
- [x] #7 ADRs updated: observability.md (uvicorn propagation, alerting, liveness and redaction mechanism, middleware order, HTTP field-name rule with the audit and legacy-webhook exceptions, caller IP as personal information, Checks, Changes), health-checks.md liveness lines, errors-and-http.md uncaught-500 paragraph
- [x] #8 Notes added with the CLI: TASK-94 (5xx pattern { $.event = "http_request_completed" && $.['http.response.status_code'] >= 500 }), TASK-150 (duration is a log field), TASK-28 (middleware order), TASK-191 (not an audit record), TASK-83.16 (no email or person id on the event), TASK-37.4.3 (traffic query over both shapes)
- [x] #9 Tests: unit tests for the middleware (success, error, disconnect, liveness, redaction, _OTHER, user-agent cap, streaming duration) and an integration launch of uvicorn --factory showing one event per request with request_id and no uvicorn.access line
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (decisions L1-L13, approved by the human 2026-12-17)

1. Tests first:
   - Unit: app/tests/unit/server/test_server_access_log_emit.py, ASGI-level with a stub app.
   - Integration: app/tests/integration/server/test_server_uvicorn_launch_logging.py updated to expect the event and no uvicorn.access line.
2. app/server/access_log.py: AccessLogMiddleware, pure ASGI (never BaseHTTPMiddleware, which breaks contextvars).
   - Wrap send: take the status from http.response.start; read perf_counter at entry and at the final http.response.body (more_body false).
   - Log in finally; read scope["route"].path after the inner app returns.
   - On an exception, log status 500 with error.type and re-raise.
   - Redaction reuses infrastructure.logging redact_path plus the OTel signature-key list.
3. app/server/server.py: add the middleware just before RequestIdMiddleware, so the request id stays outermost and the access log is second.
4. [logging] settings: user_agent_max_chars (default 256, bounds 32-2048). redacted_route_templates stays. The liveness paths stay a constant, because they are the health-check contract.
5. app/infrastructure/logging/setup.py: uvicorn.access gets no handler and propagate=False. uvicorn checks hasHandlers() per connection, so it then skips the call.
6. Delete the two filters and their tests.
7. Update the ADRs (observability.md, health-checks.md, errors-and-http.md) and add the task notes (AC #8).
8. Gates: ruff, targeted tests, import contracts, settings key ownership, package shape, test seams, task references; full mypy once under the lock.

Blast radius: application logs only.
- No terraform, IAM or alarm change. The error metric's skip regex (terraform/local.tf:25) already skips INFO lines.
- bin/deploy-checks.zsh does not read access lines.
- Rollback: one git revert.
- Change notice for operators who search CloudWatch for uvicorn.access.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented per plan v2.
- app/server/access_log.py: AccessLogMiddleware, added second after RequestIdMiddleware in server/server.py.
- [logging] user_agent_max_chars: default 256, bounds 32 to 2048.
- uvicorn.access: no handler, no filter, no propagation.
- infrastructure/logging/filters.py and its two test files deleted. paths.redact_path is kept: the middleware uses it.
- Known methods follow OTel's current set, which includes QUERY beside RFC 9110 and PATCH. AC #1 names only RFC 9110 + PATCH.
- Redaction matches the decoded scope path the router matches, so a percent-encoded prefix (/h%6Fok/<token>) is caught too. uvicorn's line had logged raw_path since 0.55, so such a request would have logged its token. A test covers this.
- ADRs updated: observability.md (new access event and caller-address paragraphs; :22, :28, :32, :36, :42, Checks, Changes), health-checks.md, errors-and-http.md, security.md and webhooks.md (wording and Changes).
- Notes added to TASK-94, 150, 28, 191, 83.16 and 37.4.3. The TASK-37.4.3 note carries the Logs Insights query over both shapes.
- terraform untouched. local.tf's HTTP/1.x skip clause is dead and is TASK-94's to delete.
Verification:
- pytest over tests/unit/server, tests/unit/infrastructure, tests/unit/bin and tests/unit/contracts: 2437 passed. tests/integration/server and tests/integration/infrastructure/logging (uvicorn launch): passed.
- ruff clean. lint-imports: 21 kept. Settings key ownership, package shape, test seams and task references: OK.
- Full mypy: 28 errors in 8 untouched files, main's baseline.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
uvicorn's text access line is replaced by one http_request_completed event per HTTP request.
- Fields: OpenTelemetry HTTP fields, a duration and the request id.
- Logged by a pure ASGI middleware second in the stack.
- uvicorn.access is turned off.
- The liveness DEBUG and URL-credential redaction rules move into the middleware, now also catching percent-encoded paths, plus OTel's signature query keys.
- New setting: [logging] user_agent_max_chars.
- The ADRs record the event, its field-name rule and the caller's address as personal information.
- Upcoming tasks (94, 150, 28, 191, 83.16, 37.4.3) carry the follow-on notes.
Application logs only; one revert undoes it.
<!-- SECTION:FINAL_SUMMARY:END -->
