---
id: TASK-116.1
title: >-
  Actor reference and Authenticator contract in contracts/security over the
  current implementation
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
labels:
  - security
  - contracts
  - phase-4
dependencies: []
parent_task_id: TASK-116
priority: high
ordinal: 567000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Carved out of TASK-116 on 2026-12-07 (TASK-37.6.1 plan v2 R1, human-approved), row 22.6b. Capabilities may not import infrastructure/ or server/ (import-linter contract b, plugin-architecture.md), so a capability route needs the current user through a contract.

Scope:
- app/contracts/security/: a frozen actor reference (kind user or machine, issuer, subject, display email) and an Authenticator Protocol that resolves the caller of an HTTP request (401 when absent or invalid).
- The host registers an implementation in the svcs registry backed by today's infrastructure/security code (JWT, JWKS, dev bypass unchanged).
- Routes resolve it through svcs.fastapi.DepContainer (dependency-injection.md), as capabilities/webhooks/entrypoints/http.py get_ingress does.
- The edge route probe (tests/unit/server/edge_route_probe.py) counts a route depending on the contract as authenticated.
- dependency-injection.md: routes obtain the principal through svcs.
- Interim (human, 2026-12-07, R1-D1): until TASK-83 resolves people, the actor reference is the token's issuer and subject; people-and-accounts.md gains the tolerated line.

Out of scope: moving JWT/JWKS/limiter to server/security and rewriting importers (TASK-116 remainder); permissions (TASK-131.1).
Size: ~150 production LOC. Production: no behaviour change. Revert: one revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 An actor reference value type and an Authenticator Protocol live in app/contracts/security/ and import nothing from infrastructure/ or server/ (import-linter)
- [ ] #2 The host registers the Authenticator in the svcs registry over today's JWT validation; issuer, audience, algorithm pinning and the dev-bypass guards are unchanged (existing tests pass)
- [ ] #3 A route depending on the contract answers 401 without a valid bearer token and receives the actor reference with one (test)
- [ ] #4 The edge route probe counts a contract-dependent route as authenticated (test)
- [ ] #5 dependency-injection.md and people-and-accounts.md record the route pattern and the interim actor identity (review)
<!-- AC:END -->
