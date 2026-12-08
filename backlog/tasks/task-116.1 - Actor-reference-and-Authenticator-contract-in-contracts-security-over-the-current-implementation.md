---
id: TASK-116.1
title: >-
  Actor reference and Authenticator contract in contracts/security over the
  current implementation
status: Done
assignee:
  - '@me'
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-07T21:55:00Z'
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
- [x] #1 An actor reference value type and an Authenticator Protocol live in app/contracts/security/ and import nothing from infrastructure/ or server/ (import-linter)
- [x] #2 The host registers the Authenticator in the svcs registry over today's JWT validation; issuer, audience, algorithm pinning and the dev-bypass guards are unchanged (existing tests pass)
- [x] #3 A route depending on the contract answers 401 without a valid bearer token and receives the actor reference with one (test)
- [x] #4 The edge route probe counts a contract-dependent route as authenticated (test)
- [x] #5 dependency-injection.md and people-and-accounts.md record the route pattern and the interim actor identity (review)
- [x] #6 A refused bearer token on today's get_current_user path answers 401 with WWW-Authenticate: Bearer error="invalid_token" and an unchanged body (test)
- [x] #7 [[security.issuers]] accepts an optional token_type, validated at boot; production.toml sets it on the Backstage issuer and the new path refuses a token whose typ header differs (tests)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-07 (human): plan v2 with Q1, Q2 and Q3 as recommended, plus V8. Row 22.6b.

Rules: plugin-architecture.md (contracts/ holds stdlib, typing and other contracts only; no svcs, contract (l); capabilities never import infrastructure/ or server/, contract (b)); dependency-injection.md (one host factory per contracts Protocol; HTTP routes resolve from svcs.fastapi.DepContainer; construction does no network I/O and is resolved once at boot); security.md (sub identifies the subject, email is display and correlation only; token scopes grant API access only; every /api/v1/ route authenticates unless public by decision); people-and-accounts.md (OIDC keys on issuer plus subject); errors-and-http.md (UNAUTHORIZED with UNAUTHENTICATED maps to 401); R1-D1: until TASK-83 the actor is the token's issuer and subject.

Decisions
- D1 Shape. contracts/security: ActorKind (StrEnum: user, machine) and ActorReference, frozen and slotted: kind, issuer, subject, display_email (str | None, compare=False). Identity and equality are (kind, issuer, subject); an empty issuer or subject is refused. A user actor is people-and-accounts.md's platform account (platform backstage, tenant = the trusted issuer, account_id = the entity ref in sub); TASK-83 adds an optional person id (additive), so (issuer, subject) stored before it stays resolvable through the account's link. display_email is the IdP-asserted email claim: display and, until TASK-83, the membership lookup (R1-D1); never a key.
- D2 Contract. Authenticator Protocol: async authenticate(bearer_token: str) -> OperationResult[ActorReference]. The token is present: the entry point decides "no credentials" (anonymous, for TASK-131.1's everyone level). A refused token is UNAUTHORIZED with error code UNAUTHENTICATED. No token-scope check (scopes grant API access only; the access routes keep theirs until TASK-131).
- D3 Host implementation. server/security/authenticator.py (TASK-116's target package; __init__ without side effects): JwtAuthenticator(jwks_manager, security_settings, environment) over validate_jwt_token in asyncio.to_thread (a key-set fetch blocks). Kind comes from the token (RFC 9068 2.2): a Backstage token is a user only when sub is a user: entity ref; any other subject is refused until TASK-194 maps machine principals. A token without sub is refused (new path only). Never logs the token.
- D4 One dev-bypass check: dev_bypass_accepts(token, settings, environment) in infrastructure/security/current_user.py, called by get_current_user and JwtAuthenticator; the bypass actor is kind user, issuer urn:sre-bot:dev-bypass, subject and display_email dev@local; same WARNING.
- D5 Registration. server/services.py: CoreService(Authenticator, _build_authenticator) from get_jwks_manager(), get_security_settings() and host_info().environment; no network I/O at construction (the JWKS warmup stays in _initialize_security_services). A static fake authenticator in tests/fixtures registered by build_fake_service_registry (StaticConfiguredSystems precedent; host contracts need no fake per check_fake_coverage).
- D6 Route pattern. Each entry point writes its own dependency: HTTPBearer(auto_error=False) (keeps the OpenAPI bearer scheme) and svcs.fastapi.DepContainer, then await services.aget(Authenticator). No token: 401 with bare WWW-Authenticate: Bearer. Refused: 401 with Bearer error="invalid_token", no error_description (RFC 6750 3.1, RFC 9110 15.5.2, OWASP generic errors). Until TASK-28.5 (22.6c) the body is today's {"detail": "Not authenticated"}. Rejected: Starlette AuthenticationMiddleware (runs on every request including the webhook ingress; untyped request.user; no OpenAPI scheme) and dependency_overrides placeholders (a test mechanism).
- D7 Edge probe. A route is authenticated when its tree holds get_current_user, or a dependency returning ActorReference (typing.get_type_hints) with an HTTPBearer scheme under it. The rule is a helper the probe and a unit test share; edge_allow_list.py's failure message names both forms; PUBLIC_BY_DECISION unchanged. security.md gains the Check.
- D8 Not now (doc-1, doc-2: no shims; a move rewrites every importer): importers of infrastructure.security stay, and infrastructure.security does not join import-linter contract (k) (TASK-116 remainder). get_current_user keeps its "unknown" default for a token without sub.
- Q1 Per-issuer token rules: an optional token_type in [[security.issuers]] (boot-validated like the other keys). production.toml sets token_type = "vnd.backstage.user" on the Backstage issuer (the Backstage plugin forwards the signed-in user's identity token unchanged; no live consumer of the new path). The new path refuses a token whose header typ differs; get_current_user's acceptance is unchanged apart from Q3. aud "backstage" stays accepted as a recorded risk: Backstage cannot audience a token for an outside service.
- Q2 The CDS sign-in resolver adds an email claim to Backstage user tokens, so R1-D1's membership by email holds for forwarded user tokens.
- Q3 The one named behaviour change: a refused token on today's path (validate_jwt_token's 401) gains WWW-Authenticate: Bearer error="invalid_token"; body unchanged (RFC 9110 15.5.2 MUST; TASK-165.2 AC #6). Developer FYI change notice.

Steps (TDD)
1. Tests first: tests/unit/contracts/test_contracts_security_actor_reference.py; tests/unit/server/security/test_server_security_authenticator_resolve.py (runtime-generated EC P-256 and RSA keys, a stub key-set client; valid, missing sub, non-user subject, wrong typ, untrusted issuer, wrong audience, expired, HS256, garbage; bypass guards; the token never in captured logs); tests/unit/server/test_server_security_contract_route.py (reference route: 401 challenges, the actor, the OpenAPI bearer scheme); tests/unit/server/test_server_edge_route_probe_contract.py; the Q3 header on get_current_user's refused token; test_server_services_registration.py (registered, resolved at boot, no outbound connection); [[security.issuers]] token_type validation and the production value.
2. contracts/security (actor, authenticator, __init__ exports).
3. dev_bypass_accepts extracted; get_current_user calls it.
4. token_type setting; Q3 header in validate_jwt_token's 401.
5. server/security/__init__.py and authenticator.py; services.py registration; the static fake in the fake registry.
6. edge_route_probe.py uses the shared helper; edge_allow_list.py message.
7. ADRs: security.md (Authentication: per-issuer token_type, Backstage rules and the aud risk, the RFC 6750 challenge rule; Identity: the actor reference, User tolerated until TASK-116; Edge: the probe accepts the contract, plus a Check; Changes line); dependency-injection.md (routes obtain the principal from the Authenticator through their own dependency; the shared-dependency home is per entry point; In place; Changes); people-and-accounts.md (tolerated until TASK-83: callers named by (issuer, subject) as the platform-account key in new records such as audit actors; the CDS Backstage resolver adds an email claim, used for display and the interim membership lookup, never a key; Changes).
8. Gates: ruff, targeted tests, make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references; at the end mypy, then pytest, under the shared lock.

Blast radius and rollback: Q3's header on 401 answers of the access and geolocate-free authenticated routes (one header added, body unchanged); boot gains one core-service construction with no network I/O; no terraform, no SSM name, no table. One revert.
Size: about 200 production LOC, 8 production files plus the probe, tests and 3 ADRs.
Change notice: developer FYI for Q3's header.
Shared files with Lane A: contracts/, server/services.py, tests/fixtures/service_registry.py, infrastructure/security/current_user.py, base.toml, production.toml, security.md, dependency-injection.md, people-and-accounts.md: whichever PR merges second keeps both sides.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
What changed (2026-12-07, row 22.6b, plan approved by the human):
- app/contracts/security/: ActorKind (user, machine), ActorReference (frozen, slotted; identity (kind, issuer, subject); display_email compare=False; empty issuer or subject refused; docstring per V8: the people-and-accounts.md platform-account key) and the Authenticator Protocol (async authenticate(bearer_token) -> OperationResult[ActorReference]; refusal UNAUTHORIZED/UNAUTHENTICATED).
- app/server/security/authenticator.py: JwtAuthenticator over validate_jwt_token in asyncio.to_thread. Kind rule as built: a user actor only from a token whose typ is vnd.backstage.user and whose sub starts with user:; when the issuer names a token_type the typ must equal it; a token without sub or of unknown kind is refused (deny by default until TASK-194). Refusals log token_refused with the issuer and a reason, never the token.
- infrastructure/security/current_user.py: dev_bypass_accepts(token, settings, environment), the one bypass check, used by get_current_user and JwtAuthenticator (dev actor: user, urn:sre-bot:dev-bypass, dev@local).
- infrastructure/security/settings.py: optional IssuerEntry.token_type (a parameterless media type, validated at boot); issuer_config omits it when unset. config/production.toml sets token_type = "vnd.backstage.user" on the Backstage issuer; base.toml's comment names the key.
- infrastructure/security/jwt.py (Q3): every 401 of validate_jwt_token carries WWW-Authenticate: Bearer error="invalid_token" (bare Bearer for the unreachable empty-credential case); bodies unchanged.
- server/services.py: CoreService(Authenticator, _build_authenticator), no network I/O at construction. tests/fixtures: static_authenticator.py registered by build_fake_service_registry; bearer_tokens.py (runtime-generated EC/RSA keys, minted tokens, stub key set).
- Edge: tests/unit/server/edge_route_probe.py dependant_authenticates (get_current_user, or an ActorReference-returning dependency with an HTTPBearer under it), shared with test_server_edge_route_probe_contract.py; edge_allow_list.py's message names both forms.
- The settings summary masks security.issuers.token_type (the redactor's token pattern); pinned in test_configuration_slices_secret_typing.py (the value is public).
- ADRs: security.md (token type and kind, Backstage aud accepted risk, challenge rule, identity, edge rule, Check, Changes), dependency-injection.md (route pattern, per-entry-point dependency home, rejected alternatives, in-place line corrected, Changes), people-and-accounts.md (Backstage email claim observed; tolerated (issuer, subject) in new records until TASK-83; Changes).
- Correction to the plan's blast-radius line: only the access package's routes use get_current_user, so Q3's header reaches only their refused-token 401s.

Evidence:
- cd app && uv run ruff check . : All checks passed; ruff format --check: 1494 files already formatted.
- make check-import-contracts (16 kept, 0 broken), check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references: OK.
- flock ... uv run mypy . --exclude '(?:^|/)\.venv(?:/|$)': Found 30 errors in 9 files (checked 551 source files), all in the known baseline files; none in a touched file.
- flock ... uv run pytest tests --ignore=tests/smoke: first run 1 failed (the masked-name pin above), 9446 passed; after the fix 9447 passed, 0 failed.

Left for the human: commit, push, PR; the developer FYI change notice ships with the PR. No post-deploy check beyond the deploy itself.

2026-12-07 review fixes (#1941, two Copilot threads): (1) an unverified iss that is not a non-empty string (an array or object raised TypeError in the issuer lookup, a 500) is now 'Issuer not found in token' on both paths (get_issuer_from_token), tests on the contract and on get_current_user; (2) a user actor needs a full Backstage user entity ref user:<namespace>/<name> within Backstage's naming rules (namespace [a-zA-Z0-9] runs separated by '-', name runs separated by '-', '_' or '.', each at most 63; sub is canonical per the Backstage identity-resolver docs), not just the user: prefix; 17 malformed subjects refused, 4 valid forms accepted. tests/fixtures/bearer_tokens.py signs raw claims through the JWS layer so malformed claims can be minted. security.md wording aligned.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
ActorReference and the Authenticator contract in contracts/security; JwtAuthenticator registered as a core service over today's JWT validation (kind from the token, per-issuer token_type, production vnd.backstage.user); one shared dev-bypass check; the edge probe accepts the contract's route shape; refused-token 401s carry the RFC 6750 invalid_token challenge; security.md, dependency-injection.md and people-and-accounts.md updated.
<!-- SECTION:FINAL_SUMMARY:END -->
