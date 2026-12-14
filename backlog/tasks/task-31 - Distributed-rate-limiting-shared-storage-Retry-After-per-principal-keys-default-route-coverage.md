---
id: TASK-31
title: >-
  Distributed rate limiting: shared storage, Retry-After, per-principal keys,
  default route coverage
status: Done
assignee: []
created_date: 2026-07-07 19:56
updated_date: '2026-12-11T21:12:00Z'
labels:
  - security
  - phase-4
milestone: m-4
dependencies:
  - TASK-3
  - TASK-28
references:
  - decisions/security.md
  - https://github.com/cds-snc/sre-bot/issues/1285
priority: medium
ordinal: 31000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Aligns with decisions/security.md (Rate limiting), as amended by the SEC.2 plan (H68, OQ2 (a)) and the SEC.2c plan v2 (approved 2026-12-11, H79). Row SEC.2c (doc-11). Today the limiter is SlowAPI on memory storage, per process (meaningless across the 2 ECS tasks); it covers only /version, /health and legacy /hook, and answers 429 as {"message": ...} with no Retry-After. SlowAPI 0.1.10 calls the synchronous limits storage, so a shared store would block the event loop on every limited request; it is replaced.

Shape (plan v2):
- A RateLimiter hosting contract in contracts/security, with a Valkey adapter (limits.aio, moving window, IAM auth, fail open) and an in-memory fake in infrastructure/rate_limit (cloud-portability.md contract 4). Capabilities reach it from the container: import-linter contract (b) bars them from server/ and infrastructure/, and Lane B's TASK-49 consumes it.
- The HTTP policy in server/security ([rate_limit]): per principal (kind, issuer, subject) when authenticated, per address otherwise and on failed authentication; exemptions by route declaration (health per replica with no store; webhook ingresses until TASK-49); 429 problem details with Retry-After.
- The store: ElastiCache Serverless Valkey with IAM auth, its endpoint in production.toml ([rate_limit_store]; configuration.md:43 and :45, no SSM name).

Subtasks, one PR each, in order: TASK-31.1 terraform (cache, IAM user, security group, connect grant, budget); TASK-31.2 contract and adapter, dark (size exception); TASK-31.3 cutover (policy, SlowAPI removed, ADRs). This task closes with TASK-31.3.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Two instances sharing the store enforce one combined limit (conformance test against the fake and real Valkey; TASK-31.2)
- [x] #2 A 429 is application/problem+json and carries Retry-After (test; TASK-31.3)
- [x] #3 Authenticated callers are keyed by (kind, issuer, subject), others and failed authentications by client address (test; TASK-31.3)
- [x] #4 security.md, health-checks.md, errors-and-http.md, configuration.md, cloud-portability.md, testing.md and deployment.md are amended; the store lands in a terraform PR before its consumer (TASK-31.1)
- [x] #5 Every limit runs on the RateLimiter contract, on the shared store in deployed environments except the per-replica health and legacy webhook limits, with no blocking call on the event loop; SlowAPI is removed (test; TASK-31.3)
- [x] #6 Every application route has a limit chosen from its declaration, never from a request header; the documentation pages and unknown paths are left to the WAF per-address rule (test; TASK-31.3)
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 PR references decisions/security.md
- [x] #2 Each environment's configuration file names its limiter store (memory for local and ci, the Valkey endpoint for production)
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-116.1 plan, human-approved): step 2's per-principal key is the actor reference's (issuer, subject), not sub alone: a subject is unique only within its issuer.

2026-12-10 (SEC.2 plan, OQ2 (a), human-approved, H68): SlowAPI is replaced by the limits async API on ElastiCache Serverless Valkey (async+valkey://), built in server/security; TASK-49 reuses it. Description and ACs rewritten accordingly; planned in its own session (SEC.2c).

2026-12-11 (SEC.2c plan v2, approved as recommended, H79 and H70; tmp/sec-2c/plan.md, untracked): v1's server/security-only limiter could not be reached by TASK-49 (import-linter contract (b)), so the limiter is a hosting contract; the endpoint goes in production.toml, not an SSM name (configuration.md:43/45, deployment.md:24); keys follow security.md:22 (kind, issuer, subject); per-address only for anonymous routes and failed authentication (security.md:28); store failure fails open with one ERROR rate_limit_store_unavailable per instance per interval, caught by the error alarm (authorization.md:55 precedent; Envoy, Kong); a Valkey service in CI and the devcontainer runs the conformance suite; defaults 60/min anonymous per address, 600/min per principal; H70: about US$7/month (ca-central-1 US$0.092/GB-hour, 100 MB minimum, US$0.0025 per million ECPUs), US$15 ElastiCache budget. Scope notes: TASK-49 consumes the contract (Lane B hand-off, doc-11); TASK-215 reviews the per-IP WAF rule against one authenticated caller behind one address and the count-only APIRatesEvaluation rule; TASK-164 takes the ratelimit deploy check; TASK-116 keeps only the JWT, JWKS and dev-bypass move.

2026-12-11 (TASK-31.3): two criteria reworded to what shipped: the legacy webhook limit counts per replica, because its URL id is a credential and must not be a key in the shared store, and no route is exempt by a setting. local and ci inherit base.toml's in-process store. Done once TASK-31.3's post-deploy check passes.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Rate limits are shared across replicas on ElastiCache Serverless Valkey through the RateLimiter contract, failing open, with SlowAPI removed (TASK-31.1 #1985, TASK-31.2 #1988 and #1991, TASK-31.3 #1993).
<!-- SECTION:FINAL_SUMMARY:END -->
