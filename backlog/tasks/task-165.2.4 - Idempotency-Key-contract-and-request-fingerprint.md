---
id: TASK-165.2.4
title: Idempotency-Key contract and request fingerprint
status: Done
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-17T21:52:00Z'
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
- [x] #1 A missing or malformed key is 400, a key reused with another body is 422 and one still running is 409, as RFC 9457 problems with their rows in errors-and-http.md.
- [x] #2 One caller's key never matches another caller's or another route's.
- [x] #3 decisions/reliability.md holds the rule, how long a key is kept and the revision of the IETF draft it follows.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v1 (2026-12-17). Ships ahead of its only consumer TASK-165.2.5 as a dark slice (human, 2026-12-17: Lane A's queue is blocked on TASK-83.16; doc-11 item 3 split). Size: about 200 production lines, one subsystem; no exception needed.

Sources: draft-ietf-httpapi-idempotency-key-header-09 (21 Nov 2026, expires 2027-05-25, not an RFC): sf-string field (2.1), unique key, resource may define uniqueness (2.2), optional expiry it SHOULD publish (2.3), optional fingerprint (2.4), 400 missing, 422 reused with another payload, 409 still outstanding (2.7), validate the key format and scope it to the caller (5). Practice: Stripe (255 chars, 24 h, mismatch is an error, concurrent conflicts not stored), AWS Powertools (in-progress lock with expiry, exceptions delete the record, 1 h default), Adyen (per-account scope), brandur.org (unique per user and key).

Decisions (each with a recommendation; the human validates):
I1 Where. app/contracts/http/idempotency.py: the header parser, the scoped key, the fingerprint and a small final guard over contracts.coordination.IdempotencyStore (the facade already lives in contracts). A FastAPI dependency alias for the header in the same module. No new store, no store contract change. Recommended.
I2 Header format. Accept the draft's sf-string ("...") and, leniently, the bare token most clients send; 1 to 255 characters of [A-Za-z0-9._:-] (UUIDs fit). Anything else, or an empty value, is 400 idempotency-key-invalid; absent is 400 idempotency-key-missing. Bounds are typed settings with a default (max length). Recommended.
I3 Scope. Claim key http:<route id>:<sha256 of actor kind, issuer, subject, route id and the key>. One caller's key never matches another caller's or route's (AC #2); the raw key and the caller never appear in the store or logs. The consumer derives its domain id (TASK-165.2.5: the incident id, uuid5) from the scoped key, so two callers using the same key get two incidents. Recommended.
I4 Fingerprint. SHA-256 of the validated request model's canonical JSON (model_dump(mode="json") then json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)), not the raw bytes: whitespace and key order do not change it; the model already rejects what JCS would. Stored in the completed outcome as `request_fingerprint`. Recommended over raw bytes (a reformatted retry would be a false 422) and over RFC 8785 (no dependency needed for a validated model).
I5 Outcomes. NEW: run, then complete with {request_fingerprint, result}; a raised error releases the claim so a retry runs again (reliability.md); a returned client error is the consumer's choice to store. COMPLETED, same fingerprint: replay the stored result. COMPLETED, another fingerprint: 422 idempotency-key-reused. IN_PROGRESS: 409 idempotency-key-in-progress, whatever the body (the draft's outstanding request), with Retry-After: 1. Recommended.
I6 Retention. A completed key lives as long as the coordination record TTL ([coordination] record_ttl_seconds, 1 h today); the in-progress lease is in_progress_ttl_seconds (300 s). reliability.md publishes both. After expiry the same key runs as new; for TASK-165.2.5 the derived incident id makes that a replay of the same incident (no 422 check after 1 h). Recommended for now. Alternative: 24 h like Stripe, which needs a per-claim TTL on complete() (store contract change in both adapters and the fake): defer until a caller needs it.
I7 Problems. Four urn:problem types through problem_for's PERMANENT_ERROR table (error codes idempotency_key_missing, idempotency_key_invalid -> 400, idempotency_key_reused -> 422, idempotency_key_in_progress -> 409), rows in errors-and-http.md, OpenAPI via problem_responses(400, 409, 422) on the consuming route. Recommended.

Steps (TDD):
1. Tests first: app/tests/unit/contracts/http/test_http_idempotency_key_parse.py (sf-string, bare token, empty, too long, bad characters, absent), test_http_idempotency_key_scope.py (callers, routes, no raw key in the claim key), test_http_idempotency_guard_outcomes.py over InMemoryConditionalWriteStore (new then complete, replay, reused 422, in-progress 409 with Retry-After, raised error releases), test_http_problem_idempotency_status.py (four codes map to 400/400/422/409 problems).
2. contracts/http/idempotency.py; the codes in problem.py's table; settings for the bounds on the owning slice.
3. decisions/reliability.md: the HTTP Idempotency-Key rule (format, scope, fingerprint, outcomes, retention, draft -09 cited); errors-and-http.md rows; Changes entries.
4. Also in this PR's first commit: TASK-164's closing edits (/workspace/tmp/task-164/close-task-164.md: runbook Rehearsals row, the non-JSON WARN wording, TASK-164 notes and Done).

Not in scope: the route and the declare wiring (TASK-165.2.5). Blast radius: none at runtime (no consumer); the TASK-164 edits are a runbook row and a CI message. Rollback: git revert.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 implementation (plan v1, I1-I7 approved by the human):
- AC #1: ErrorCode IDEMPOTENCY_KEY_MISSING, _INVALID (400 by default), _REUSED (422 row), _IN_PROGRESS (409 row, Retry-After 1) in problem_for; rows in decisions/errors-and-http.md. tests/unit/contracts/http/test_contracts_http_problem_map.py pins the four statuses and the Retry-After.
- AC #2: scoped_claim_key hashes kind, issuer, subject, route id and key; test_contracts_http_idempotency_scope_derive.py (other caller, route or issuer never matches; no raw key or subject in the claim key).
- AC #3: decisions/reliability.md 'Idempotency-Key on HTTP' (format, scope, fingerprint, outcomes, retention = [coordination] record_ttl_seconds 1 h and in_progress_ttl_seconds 300 s, draft -09 cited), Checks line, Changes.
- Guard: IdempotentRequests.begin/finish/abandon over IdempotencyStore; test_contracts_http_idempotency_guard_outcomes.py over the in-memory store (run, replay, 422, 409 for either body, abandon frees the key). Parser: test_contracts_http_idempotency_key_parse.py.
- [server] idempotency_key_max_chars (255, 16 to 1024) in ServerSettings and base.toml; read by TASK-165.2.5's route.
- Deviation from I1, for the layering: the FastAPI Header alias is not in contracts (contracts import no web framework); the consuming route declares it, as the If-Match routes do. contracts/http/idempotency.py exports IDEMPOTENCY_KEY_HEADER for it.
- Gates: ruff clean; tests/unit/server, tests/unit/contracts, tests/unit/infrastructure/configuration and the deploy configuration run 1233 passed (clone venv: the shared venv predates the queue entry point); env-example drift and settings ownership tests pass; lint-imports 21 kept; settings-key-ownership, package-shape, test-seams, task-references OK; full mypy 28 errors in 8 files (main baseline), none in changed files.
- Dark: no route reads the header until TASK-165.2.5.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The Idempotency-Key contract in app/contracts/http/idempotency.py: the draft -09 header read (quoted or bare, bounded by [server] idempotency_key_max_chars), a claim key scoped to caller and route, a canonical-JSON SHA-256 fingerprint, and a guard over IdempotencyStore that runs, replays, or answers 422 (reused) or 409 with Retry-After (in progress). reliability.md and errors-and-http.md record the rule; dark until TASK-165.2.5's route uses it.
<!-- SECTION:FINAL_SUMMARY:END -->
