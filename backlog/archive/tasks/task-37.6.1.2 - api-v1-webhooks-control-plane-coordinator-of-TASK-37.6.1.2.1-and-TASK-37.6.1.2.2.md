---
id: TASK-37.6.1.2
title: >-
  /api/v1/webhooks control plane: coordinator of TASK-37.6.1.2.1 and
  TASK-37.6.1.2.2
status: Done
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-09T22:01:00Z'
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
Slice 2 of TASK-37.6.1 (plan v2, human-approved 2026-12-07), row 22.6f; coordinator since plan v2 of this task (human-approved 2026-12-09), which split it by production impact:
- TASK-37.6.1.2.1 (row 22.6f.1, dark): the conditional-request contract in contracts/http, the 409 rows (INVALID_STATE, WRITE_CONFLICT), WebhookAdmin's RevisionMatch and bounded re-read, errors-and-http.md and webhooks.md 5b.
- TASK-37.6.1.2.2 (row 22.6f.2, production): the /api/v1/webhooks routes, the webhooks.admin permission, register_routes, the developer notice and the first-authenticated-route check.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 TASK-37.6.1.2.1 and TASK-37.6.1.2.2 are Done
- [x] #2 The ADR edits of plan v2 have landed with the slice that implements them (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-09). Supersedes v1. Each question was assessed against every ADR, the open backlog/docs documents (doc-11 rows 22.x, doc-15 E4-E6, doc-1, doc-2, the stack handoffs), and prior and upcoming tasks.

Already settled (no question)
- Route dependencies live in the webhooks entry point (dependency-injection.md 2026-12-07; prior: TASK-116.1, TASK-131.1, TASK-28.5).
- Source address: uvicorn's forwarded-header client (security.md, observability.md).
- No WAF change: /api/v1/ is open (security.md 2026-11-03, TASK-163).
- Body and query 422 stays FastAPI's own until the TASK-28 remainder.
- 403 makes no audit record (observability.md).
- webhooks.admin: ROLE, WRITE, not privileged (authorization.md; TASK-131.1 note).

Q1 INVALID_STATE status
- ADR: covered. errors-and-http.md says a 409 row is added by its first consumer, and this task is that consumer. No conflict.
- Prior: TASK-37.6.1.1 registered INVALID_STATE at 400 and deferred the decision here. TASK-145.8.1 coined INCIDENT_RECORD_CONFLICT and STATUS_UPDATE_CONFLICT, which no route serves yet.
- Upcoming consumers of a 409:
  - TASK-37.6.1.3: destinations on an unreadable record.
  - TASK-47: rotating the secret on the legacy tier.
  - TASK-165.2 to 165.4 (doc-15 E4 to E6): incident API writes and conflicts.
  - TASK-83.4 and 83.7: claiming an identity already claimed (people-and-accounts.md Checks: "fails with a conflict").
- Practice: RFC 9110 15.5.10 gives 409 for a conflict with the resource's current state that the caller can resolve. Google maps FAILED_PRECONDITION to 400, the one dissent, but moved concurrency conflicts to ABORTED 409 (AIP-154, 2021-03-05).
- Fix: add the row INVALID_STATE -> 409. Generalise the ADR wording: "a code for a state that forbids the action, or for a write conflict, is 409; its row is added when it is first served over HTTP".
- Scope: TASK-165.2 gets a note that its conflict codes take 409 rows (Lane A applies it).

Q2 A lost guard on a write that named no revision
- ADR: CONFLICT.
  - webhooks.md 5b says a guard "reported unmet ... is otherwise a 412", and TASK-37.6.1.1 built exactly that.
  - outbound-clients.md (2026-11-17) rules that a lost guard is "a new read-modify-write": re-read, recompute, bounded, no sleep.
  - The incident store re-reads once on a lost record_version guard, then answers INCIDENT_RECORD_CONFLICT (incident-management.md, TASK-145.8.1).
  - RFC 9110 15.5.13 limits 412 to conditions the request sent.
- Practice: Kubernetes client-go RetryOnConflict re-reads with a small bound. Google records a read-modify-write conflict as ABORTED 409.
- Fix:
  - A conditional write (If-Match sent) never recomputes; a mismatch is 412.
  - An unconditional write (disable or enable without If-Match, and replay) re-reads and re-plans once on a lost guard:
    - already in the target state: 2xx, no write;
    - unreadable or no longer replayable: 409 INVALID_STATE;
    - otherwise it writes under the new guard;
    - a second loss is the new code WRITE_CONFLICT -> 409.
  - webhooks.md 5b is reworded to match; errors-and-http.md gets the row.
- Scope: about 25 lines in service.py (merged code, dark: nothing calls it in production).

Q3 Conditional-request parsing
- ADR: GAP. webhooks.md 5b and the TASK-37.6.1 plan say only that the ETag is opaque and If-Match is required on PATCH. There is no rule for weak tags, "*" or lists, and none outside webhooks.
- Upcoming consumers: TASK-37.6.1.3 (PATCH destinations), TASK-37.8 (revision becomes the managed-content version) and TASK-165.x (incident record writes on record_version).
- Practice:
  - RFC 9110 13.1.1: If-Match uses strong comparison, so a weak tag never matches. A list matches if any member matches. "*" matches any current representation.
  - AIP-154 and AEP-154 (header form): a mismatch is 412, and the resource also carries an etag field.
  - Microsoft OData/Dataverse: modifications require If-Match, either a real ETag or "*" as an explicit opt-out.
- Fix:
  - errors-and-http.md gains a "Conditional requests" paragraph:
    - the strong, quoted, opaque ETag on each single-resource 2xx, plus an etag field in the body;
    - If-Match evaluated as RFC 9110 13.1.1;
    - 428 when a required condition is missing, 412 when it is false;
    - 409 per Q1 and Q2.
  - contracts/http/conditional.py: a pure IfMatch.parse(header) (strong tags, any) and a strong_etag(value) formatter, shared with the incident API.
  - The service takes a RevisionMatch (revisions, any) instead of an int, which removes v1's never-matching sentinel.
- Sub-choice on "*" for PATCH:
  - (a) Recommended: honour it as RFC 9110 and OData do. It is explicit, and the field mask limits what it overwrites.
  - (b) Refuse it with 400.

Q4 Size gate (new)
- v1 estimated 330-400 lines. Q2 and Q3 add about 70-90 lines and three files (contracts/http/conditional.py, interfaces.py, domain/admin.py). That passes ~400 lines and ~10 files, and changes contracts/ shared with Lane A.
- Fix (feedback: combine the dark slices, keep the production slice separate):
  - 22.6f.1, TASK-37.6.1.2.1 (dark): the conditional-request contract, the 409 rows (INVALID_STATE, WRITE_CONFLICT), the service's RevisionMatch and bounded recompute, and both ADR edits. About 140 production lines, 7 files, no notice.
  - 22.6f.2, TASK-37.6.1.2.2 (production): the routes, permission, register_routes and README. About 300 lines, 4 files, developer notice.
- TASK-37.6.1.2 becomes the coordinator, and its ACs move to the subtasks.

Q5 The first authenticated /api/v1 route in production (new)
- Open doc: doc-15 E4, TASK-165.2 AC #6 says the incident routes run deploy-checks post "if this is the first authenticated /api/v1 route live in production". That AC also still says get_current_user, which TASK-116.1 replaced with the Authenticator contract (stale).
- ADR: security.md Checks: deploy-checks post edge shows the app, not the WAF, answering an /api/v1 path "after an allow-list change". There is no allow-list change here, but the first authenticated route is the same risk: the WAF prefix has never yet carried an authenticated route.
- Fix:
  - 22.6f.2 carries the check as an AC, read-only and agent-run: after deploy, curl the list route with no token and expect 401, application/problem+json and the bare Bearer challenge (from the app, not the WAF).
  - The next session runs it at its start, with the /version check.
  - TASK-165.2 AC #6 is reworded (Lane A): the Authenticator contract, and the first-route clause dropped.

Design and tests: as v1, with the 412/409 split above. An If-Match the API did not issue, or a weak one, matches nothing, so it is 412. On PATCH, "*" follows the Q3 sub-choice; 428 only when the header is absent.
Approved by the human 2026-12-09 as recommended (Q1-Q5; '*' honoured; the split).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 (TASK-131.1, TASK-28.5): routes follow the reference dependencies in tests/unit/server/test_server_security_contract_route.py: Authenticator, then Authorizer.require(actor, "webhooks.admin"), each refusal raised as OperationFailed; responses= from contracts.http.problem_responses(401, 403, ...). webhooks.admin is declared write, so an admin read also fails closed in an IdP outage unless a webhooks.read is split (not proposed).

2026-12-08 (TASK-37.6.1.1 plan v1, human-approved): the routes build an AuditCaller (actor from the Authenticator, surface api, source address from request.client) for every WebhookAdmin call; request_id comes from the bound contextvars. The ETag is an opaque form of revision; If-Match is required on PATCH (412 on a mismatch, 428 when missing) and optional on disable, enable and replay. An unreadable record (unknown state, auth_tier or protocol) is listed with unreadable set; writes to it are refused.

2026-12-09: both subtasks Done (#1959, #1961); the plan v2 ADR edits landed in #1959 (errors-and-http.md, webhooks.md).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Coordinator of TASK-37.6.1.2.1 (conditional requests and 409 statuses, dark, #1959) and TASK-37.6.1.2.2 (/api/v1/webhooks routes, 403 for all, #1961); both Done.
<!-- SECTION:FINAL_SUMMARY:END -->
