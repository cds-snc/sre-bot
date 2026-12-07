---
id: TASK-28.5
title: >-
  Problem details contract: problem_for and OperationFailed in contracts/, one
  host handler (dark)
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-07T21:17:00Z'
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
- [ ] #1 problem_for maps every OperationStatus and error_code per the errors-and-http.md table, 412 and 428 included (tests)
- [ ] #2 A route raising OperationFailed answers application/problem+json with request_id and no exception text; a transient result carries Retry-After (tests)
- [ ] #3 No existing route's response changes (existing tests pass)
- [ ] #4 errors-and-http.md records the contract location, 412 and 428 (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-116.1 plan, human-approved): for UNAUTHORIZED with error code UNAUTHENTICATED the problem handler sends the RFC 6750 3.1 challenge on the 401: bare WWW-Authenticate: Bearer when no token was sent, Bearer error="invalid_token" when one was refused, never an error_description (OWASP generic errors). It replaces the HTTPException the TASK-116.1 route dependency raises today.
<!-- SECTION:NOTES:END -->
