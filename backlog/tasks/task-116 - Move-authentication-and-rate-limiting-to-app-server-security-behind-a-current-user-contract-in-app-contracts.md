---
id: TASK-116
title: >-
  Move authentication and rate limiting to app/server/security/ behind a
  current-user contract in app/contracts/
status: To Do
assignee: []
created_date: 2026-09-24 20:00
updated_date: '2026-12-07T21:17:00Z'
labels:
  - plugin-architecture
  - security
milestone: m-7
dependencies:
  - TASK-106
  - TASK-109
  - TASK-24
references:
  - decisions/plugin-architecture.md
  - decisions/security.md
  - decisions/configuration.md
  - https://github.com/cds-snc/sre-bot/issues/1659
priority: medium
type: task
ordinal: 258000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/plugin-architecture.md: auth is a framework service. Its implementation is host code in app/server/, and features see only the current-user contract in app/contracts/ (one of the core-service Protocols). Today app/infrastructure/security/ holds JWT validation, JWKSManager, get_current_user (a FastAPI dependency) and the rate limiter, imported by packages/access, api/ and server/.

Scope:
- define the current-user contract (an actor type plus a way to resolve it at an entry point) in app/contracts/;
- move the JWT, JWKS, dev-bypass and limiter implementation to app/server/security/, with its SecuritySettings slice (TASK-24);
- register it in the service registry;
- rewrite every importer; routes obtain the current user through the contract.
No behaviour change: issuer, audience, algorithm pinning and the dev-bypass double guard are preserved and covered by the existing tests. The settings class moves; its configuration-file table and environment variable names do not change. No re-export is left in infrastructure/.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A current-user contract and actor type live in app/contracts/; no feature or capability imports server.security or infrastructure.security
- [ ] #2 JWT/JWKS validation, the dev-bypass guard and the rate limiter live in app/server/security/ with the SecuritySettings slice; app/infrastructure/security/ is deleted with no re-export
- [ ] #3 Existing auth tests (issuer, audience, pinned algorithms, dev-bypass double guard, CORS) pass unchanged in behaviour
- [ ] #4 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
- [ ] #5 JWT and JWKS readers take the IssuerEntry list (TASK-111.8) instead of the issuer_config dict property, which is deleted; the production dev-bypass boot refusal moves with the security code
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-37.6.1 plan v2, human-approved): the contract is carved out as TASK-116.1 (row 22.6b); the move of JWT, JWKS, dev bypass and the limiter to server/security with every importer rewritten stays here, unqueued.

2026-12-07 (TASK-116.1 plan, human-approved): the remainder also cuts every route over to the Authenticator contract (contracts/security) and retires get_current_user and the User model; infrastructure.security then joins import-linter contract (k).
<!-- SECTION:NOTES:END -->
