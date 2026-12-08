---
id: TASK-28.5
title: >-
  Problem details contract: problem_for and OperationFailed in contracts/, one
  host handler (dark)
status: Done
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-08T16:45:00Z'
labels:
  - errors
  - http
  - contracts
dependencies: []
parent_task_id: TASK-28
priority: high
ordinal: 570000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Carved out of TASK-28 step 3 on 2026-12-07 (TASK-37.6.1 plan v2 R1, human-approved), row 22.6c, one PR with TASK-131.1 under the dark-slices exception.

errors-and-http.md put operation_result_to_response in app/server/, which capabilities may not import (import-linter contract b). Amended:
- The total status map is a pure function in app/contracts/: problem_for(result) -> Problem (frozen dataclass: type urn:problem:<slug>, title, status, detail, request_id).
- A route raises OperationFailed(result); one host exception handler renders application/problem+json, with Retry-After for a transient result.
- The table gains 412 (PRECONDITION_FAILED) and 428 (PRECONDITION_REQUIRED) per error_code, and a guarded write found already applied by its own call answers 2xx.
- The Problem schema is exported for OpenAPI responses=.

Out of scope: the app-wide validation (422) and uncaught (500) handlers and security headers (TASK-28 remainder), so no existing response changes.
Production: dark (no route raises OperationFailed yet). Revert: one revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 problem_for maps every OperationStatus and error_code per the errors-and-http.md table, 412 and 428 included (tests)
- [x] #2 A route raising OperationFailed answers application/problem+json with request_id and no exception text; a transient result carries Retry-After (tests)
- [x] #3 No existing route's response changes (existing tests pass)
- [x] #4 errors-and-http.md records the contract location, 412 and 428 (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, human-approved 2026-12-08 (Q1, Q4). One dark PR with TASK-131.1 (row 22.6c).

1. contracts/http/problem.py: Problem (frozen: type, title, status, detail, request_id; headers apart from the body) and problem_for(result, *, request_id, detail=None), total over OperationStatus. NOT_FOUND 404; PERMANENT_ERROR 400 or its error code's row (PRECONDITION_FAILED 412, PRECONDITION_REQUIRED 428; 409 and 422 rows come with their first consumer); TRANSIENT_ERROR 503 with Retry-After rounded up. UNAUTHORIZED: only the caller codes reach 401 or 403: CREDENTIALS_MISSING 401 with a bare Bearer challenge, TOKEN_REFUSED 401 with error="invalid_token", PERMISSION_DENIED 403; any other code is the bot's own credential and answers a generic 502. SUCCESS is refused.
2. type urn:problem:<error-code-kebab> for 4xx (the status slug without a code); 5xx type and detail generic; title the status phrase; detail only the caller-facing text the route passes, never the operator message. Title and detail are English; clients localise from type.
3. contracts/http/errors.py: OperationFailed(result, detail=None). problem_responses(*statuses) for responses=.
4. server/problems.py: one handler for OperationFailed in create_app; request_id from the structlog context; no log for 4xx, one WARNING (503) or ERROR (502) for 5xx.
5. ErrorCode gains CREDENTIALS_MISSING, TOKEN_REFUSED, PERMISSION_DENIED, PRECONDITION_FAILED, PRECONDITION_REQUIRED; JwtAuthenticator refuses with TOKEN_REFUSED; the reference route dependency raises OperationFailed.
6. ADRs: errors-and-http.md, operation-result.md, outbound-clients.md, security.md.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-116.1 plan, human-approved): for UNAUTHORIZED with error code UNAUTHENTICATED the problem handler sends the RFC 6750 3.1 challenge on the 401: bare WWW-Authenticate: Bearer when no token was sent, Bearer error="invalid_token" when one was refused, never an error_description (OWASP generic errors). It replaces the HTTPException the TASK-116.1 route dependency raises today.

2026-12-08 implemented (plan v2). Built: contracts/http (Problem, problem_for total over OperationStatus, OperationFailed, problem_responses, PROBLEM_MEDIA_TYPE); ErrorCode gains CREDENTIALS_MISSING, TOKEN_REFUSED, PERMISSION_DENIED, PRECONDITION_FAILED, PRECONDITION_REQUIRED; server/problems.py installs the one handler in create_app (request_id from the structlog context, Content-Language en, 5xx logged once, 4xx not). JwtAuthenticator and the static fake refuse with TOKEN_REFUSED; the reference route dependency raises OperationFailed and its tests assert problem bodies, plus a 403 route through the Authorizer. ADRs: errors-and-http.md, operation-result.md, outbound-clients.md, security.md. No existing route changes: get_current_user and the access routes untouched. Gates as TASK-131.1's notes.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Problem contract (dark): problem_for total over OperationStatus in contracts/http (only caller codes reach 401/403, other UNAUTHORIZED is a generic 502, 412/428 rows, Retry-After), OperationFailed and one host handler rendering application/problem+json with request_id; JwtAuthenticator refuses with TOKEN_REFUSED; no existing response changes.
<!-- SECTION:FINAL_SUMMARY:END -->
