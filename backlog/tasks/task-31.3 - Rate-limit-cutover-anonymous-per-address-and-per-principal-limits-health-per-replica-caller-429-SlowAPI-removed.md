---
id: TASK-31.3
title: >-
  Rate-limit cutover: anonymous per-address and per-principal limits, health per
  replica, caller 429, SlowAPI removed
status: Done
assignee: []
created_date: '2026-12-11T14:23:00Z'
updated_date: '2026-12-11T21:58:00Z'
labels:
  - security
milestone: m-4
dependencies:
  - TASK-31.2
parent_task_id: TASK-31
ordinal: 595000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
SEC.2c.3 (doc-11), last of TASK-31's three PRs (plan v2, approved 2026-12-11); closes TASK-31. The [rate_limit] policy in server/security: anonymous routes limited per address (60/min), authenticated callers per (kind, issuer, subject) (600/min) through a wrapper around the registered Authenticator, failed authentications per address; exemptions by route declaration, never by header (health per replica at 50/min with no store; webhook ingresses until TASK-49); the legacy /hook keeps 300/min per webhook id and address on the contract; caller 429 as problem details with Retry-After (CALLER_RATE_LIMITED); SlowAPI and its wiring deleted; security.md, health-checks.md, errors-and-http.md and configuration.md amended. Production change: limits hold across both tasks; 429 bodies change shape.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 SlowAPI and infrastructure/security/rate_limiter.py are removed; every limit runs on the RateLimiter contract (test)
- [x] #2 A 429 is application/problem+json with Retry-After and the request id; an upstream throttle stays 503 (test)
- [x] #3 Anonymous routes are limited per address and no request header lifts the limit (test)
- [x] #4 Authenticated callers are limited per (kind, issuer, subject), another principal from the same address is admitted, and a refused token, a missing token on a protected route and a get_current_user route count per address (test)
- [x] #5 /health and /version keep 50/min per address and the legacy /hook 300/min per webhook id and address, both counted in each replica's memory; the webhook id never reaches the shared store (test)
- [x] #6 security.md, health-checks.md, errors-and-http.md and configuration.md are amended
- [x] #7 zsh bin/deploy-checks.zsh post ratelimit edge is clean after the deploy
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 section TASK-31.3 (tmp/sec-2c/plan.md, approved 2026-12-11): server/security/settings.py [rate_limit] (anonymous 60/minute, authenticated 600/minute, health 50/minute, exempt_paths the two ingress route templates); server/security/rate_limit.py (root-router dependency reading the matched route: security requirement -> skip, exempt or health -> skip, else anonymous per address; health per-replica InMemoryRateLimiter dependency; route_limit dependency; refusal raises OperationFailed PERMANENT_ERROR CALLER_RATE_LIMITED); server/security/rate_limited_authenticator.py (success -> per principal, failure -> per address) registered in server/services.py; contracts codes and problem_for 429 with Retry-After; legacy /hook decorator to route_limit (one line in Lane B's api/v1/routes/webhooks.py); deletions (rate_limiter.py, geolocate limiter, setup_rate_limiter, RateLimitExceeded handler entry, utils/tests helper, slowapi); ci.toml limits raised for Schemathesis; ADRs. H71: deploy-checks pre, then post ratelimit edge.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-11 on main fbcce7fb. Decisions at implementation: the policy is one application-wide dependency reading the matched route, because api/ sits below server/ in the import layers and a route cannot import a limit; exempt_paths is dropped, no route needs a full exemption. The legacy /hook limit stays per replica in memory: its URL id is a credential (security.md), so it is never a key in the shared store. A protected route called without a bearer token, and a get_current_user route (until TASK-116), count per address: the plan left both uncounted. The setting is principal, not authenticated: the log redactor masks any key containing auth. /docs, /redoc, /openapi.json and unknown paths run no dependency and stay with the WAF per-address rule. The in-memory limiter drops emptied windows once a minute.

Gates: ruff clean; lint-imports 20 kept; settings-key-ownership, package-shape, test-seams, fake-coverage, task-references, runtime-imports and deploy-configuration checks pass; mypy 28 errors in 8 files (main's baseline); full pytest 10504 passed, 8 skipped (no Valkey service locally; CI runs them).

Open: AC 7 after the deploy; TASK-31 closes with it.

2026-12-11 21:11 UTC: AC 7 verified on 99cb38ef (#1993): bin/deploy-checks.zsh post ratelimit edge passed; rate_limit_store_ready on 2 of 2 tasks, no rate_limit_store_unavailable, no boot or runtime error line, and the RateLimitStoreProbe close warning is gone. Anonymous volume over the 14 days before the cutover: at most 4 requests a minute from one address on the legacy public routes.

2026-12-11 (TASK-215): the ratelimit check AC #7 names passed on 99cb38ef and was then deleted from bin/deploy-checks.zsh, since TASK-31 is Done; the command in that AC is the record of what ran and no longer exists. Use deploy-checks post edge.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Rate limits moved from SlowAPI to the RateLimiter contract: 600 a minute per principal and 60 a minute per address on the shared Valkey store, health and the legacy webhook route per replica; 429 problem details with Retry-After (#1993).
<!-- SECTION:FINAL_SUMMARY:END -->
