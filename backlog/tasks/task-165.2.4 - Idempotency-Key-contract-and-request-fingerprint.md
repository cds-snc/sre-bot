---
id: TASK-165.2.4
title: Idempotency-Key contract and request fingerprint
status: To Do
assignee: []
created_date: '2026-12-14T20:23:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.2.1
parent_task_id: TASK-165.2
ordinal: 603000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Fourth slice of TASK-165.2, shipped next to TASK-165.2.5, its only consumer. One header parser in contracts/http, a key scoped per caller and route, and a fingerprint kept with the claim.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A missing or malformed key is 400, a key reused with another body is 422 and one still running is 409, as RFC 9457 problems with their rows in errors-and-http.md.
- [ ] #2 One caller's key never matches another caller's or another route's.
- [ ] #3 decisions/reliability.md holds the rule, how long a key is kept and the revision of the IETF draft it follows.
<!-- AC:END -->
