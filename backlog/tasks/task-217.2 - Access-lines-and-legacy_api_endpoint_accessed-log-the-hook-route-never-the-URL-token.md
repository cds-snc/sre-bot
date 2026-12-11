---
id: TASK-217.2
title: >-
  Access lines and legacy_api_endpoint_accessed log the /hook route, never the
  URL token
status: To Do
assignee: []
created_date: '2026-12-11T18:18:00Z'
updated_date: '2026-12-11T18:29:00Z'
labels:
  - webhooks
  - security
  - logging
dependencies: []
parent_task_id: TASK-217
priority: high
ordinal: 597000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0c.2. uvicorn's access line and api/router.py's legacy_api_endpoint_accessed write the request path, which for /hook/{webhook_id} and /api/v1/hook/{webhook_id} holds the legacy credential. A uvicorn.access filter (beside LivenessAccessFilter, decisions/health-checks.md pattern) and the legacy-call logger rewrite a path under a configured prefix to the prefix plus {webhook_id}, keeping the mount (TASK-37.4.3's access-log check reads which mount callers use) and dropping any query string's values. Prefixes are a [logging] setting, redacted_path_prefixes, default /hook/ and /api/v1/hook/. Covers the dark pipeline route too, which serves the same paths. Production; one revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A uvicorn access line for /hook/<token> and /api/v1/hook/<token> renders the path as /hook/{webhook_id} and /api/v1/hook/{webhook_id}; other paths and the liveness classification are unchanged (tests)
- [ ] #2 legacy_api_endpoint_accessed for a bare /hook request logs the redacted path (test)
- [ ] #3 [logging] redacted_path_prefixes is a typed setting with the two defaults; an environment override replaces it (test with kwargs)
- [ ] #4 observability.md states that request paths holding a credential are logged as their route (review)
- [ ] #5 A query string on a redacted path keeps its keys and drops its values, as OpenTelemetry url.query (test)
- [ ] #6 security.md's identity rule drops 'by new code': no code logs the URL token or a value derived from it (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-11 (plan v2). TDD. [logging] redacted_path_prefixes: tuple[str, ...] default ('/hook/', '/api/v1/hook/') in LoggingSettings; infrastructure/logging/paths.py redact_path(path, prefixes) returns prefix + '{webhook_id}' (the placeholder of FastAPI's path format), keeping a query string's keys and dropping values; RedactedPathAccessFilter on uvicorn.access rewrites the path argument (5-tuple, as LivenessAccessFilter reads it) before the liveness check; installed in _route_uvicorn_through_root with the loaded slice. api/router.py log_legacy_calls logs redact_path(path) and the query with values dropped on those paths. observability.md rule (sources cited) and security.md:38 wording. Tests: unit for redact_path and the filter (kwargs, no deployment file), pipeline test that an access line for /hook/<t> renders the template, legacy-call line test.
<!-- SECTION:PLAN:END -->
