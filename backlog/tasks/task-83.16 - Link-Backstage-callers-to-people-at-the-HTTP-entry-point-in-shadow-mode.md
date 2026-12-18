---
id: TASK-83.16
title: Link Backstage callers to people at the HTTP entry point in shadow mode
status: In Progress
assignee: []
created_date: '2026-12-09T19:06:00Z'
updated_date: '2026-12-18T19:38:00Z'
labels:
  - identity
dependencies:
  - TASK-83.4
  - TASK-83.5
references:
  - decisions/people-and-accounts.md
  - decisions/security.md
  - decisions/authorization.md
parent_task_id: TASK-83
priority: medium
ordinal: 582000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Created 2026-12-09 from the program-scope people review (doc-15 row 4, TASK-165.2). No TASK-83 child links Backstage callers, yet E4 (TASK-165.2) is the first API consumer that needs a person for its roster and visibility checks.

A Backstage caller is already an ActorReference (contracts/security, TASK-116.1) keyed by (issuer, subject): the people-and-accounts.md platform account (platform backstage, tenant = the trusted issuer, account_id = the user entity ref in sub). The organisation's sign-in resolver adds an email claim and no IdP subject (observed 2026-12-07), so linking follows people-and-accounts.md:
- idp_subject when the token carries an IdP subject claim (or the catalog annotation) for a trusted IdP that matches exactly one imported identity (idp, tenant, subject); an unknown subject is not linked this way;
- otherwise sso_email: Backstage sign-in requires IdP SSO, so the email claim was set by the IdP; it links when it matches exactly one active identity in an allowed domain;
- otherwise the account stays unlinked and is not refused by resolution itself.

Resolution runs where the Authenticator resolves the caller (server/security), first-seen accounts are linked on the request, and the ActorReference gains an optional person id (additive, per the TASK-83 notes). Shadow first: routes do not change behaviour on the person id until a consumer adopts it; E4 is a new consumer and reads it directly. Machine principals (TASK-194) never resolve to a person.

Not in scope: Slack callers (TASK-83.8), the resolver-claim question with the Backstage owners (deferred in people-and-accounts.md).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A Backstage caller's (issuer, entity ref) becomes one account (backstage, issuer, entity ref) and, on its first request, is linked with sso_email when its email claim matches exactly one active identity in an allowed domain of a confirmed source; otherwise it stays unlinked. Once linked it resolves by the stored link only, never by email (tests). idp_subject for Backstage waits the Backstage owners' answer (plan v2 P11)
- [x] #2 ActorReference gains person: PersonLink (linked, unlinked or unresolved, default unresolved); existing routes behave unchanged and an unlinked or unresolved caller is never refused by resolution (tests)
- [x] #3 Concurrent first requests for one account produce one account and one link (atomic claim), and the link's creation emits an audit event through capabilities/audit/api.py (tests)
- [x] #4 When a later token's email diverges from the linked identity's email, the link is flagged for SRE and its use logged, never moved to another person (tests)
- [x] #5 Machine principals never resolve to a person; resolution runs behind a setting that defaults to off (tests)
- [x] #6 Full test suite, ruff and lint-imports pass, and full mypy adds no error to main's baseline (28 errors in 8 files on 2026-12-18; pre-existing errors are called out, not fixed)
- [ ] #7 Human, before the setting is turned on in production: the Backstage owners confirm, dated, that sign-in goes only through the trusted IdP with a provider-verified email in allowed domains, with the guest provider and dangerouslyAllowSignInWithoutUserInCatalog disabled; configuration marks the issuer eligible for sso_email only with that confirmation (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-18, awaiting approval; replaces v1 after the program-scope assessment). One PR, dark: [people] backstage_link_mode = "off". Size exception (TASK-83 subtasks, human 2026-12-17).

Decisions (ADR status, prior, upcoming and sources in the session hand-off):
- P1 Where: a linking wrapper in server/security, outermost around RateLimitedAuthenticator(JwtAuthenticator) (server/services.py). Runs after token verification, before authorization, every request, idempotent (ASP.NET IClaimsTransformation, Spring JwtAuthenticationConverter, DRF authenticate). Refused or limited tokens never reach the people table; no route changes.
- P2 Boundary: server/security imports capabilities/people/api.py as the composition root (platform-entrypoints.md:40; precedent server/security/permissions.py -> capabilities.directory.api). The people capability is always present (plugin-architecture.md:46): with the plugin disabled its provider is a no-op resolver answering is_available() false.
- P3 Exports: api.py exports the CallerResolver Protocol and its provider; EmailKey, decide_sso_email and recheck_sso_email stay private (amends TASK-83.6 I2). TASK-83.8 reuses CallerResolver for Slack.
- P4 Marker: contracts/security gains PersonLink (state linked | unlinked | unresolved, person_id, active); ActorReference gains person: PersonLink = unresolved, compare=False. Defines the "unlinked marker" of platform-entrypoints.md:40 / people-and-accounts.md:94; identity, equality and the rate-limit key unchanged.
- P5 Caching: no positive cache (an unlink stops resolving at once: people-and-accounts.md:61, SP 800-63C-4 3.8.1). Steady state: get of the account claim (person_id, evidence keys) + get_person (merges, status). An unlinked account re-decides at most once per [people] caller_link_retry_seconds per process, default 60 (authorization.md:47 denied lifetime).
- P6 First seen: put the account claim (new store write for a non-Slack account), EmailKey of the token email, query GSI by_email_key, keep identity# hits, re-read each by key (GSI eventually consistent), decide_sso_email (exactly one active identity, allowed domain, confirmed source for (backstage, issuer)), link_sso_email (guarded: concurrent first requests give one link). Once linked, resolution is by the stored link only, never by email (nOAuth guidance).
- P7 Divergence: Backstage accounts have no import, so the evidence re-check runs on the request: token email key vs the claim's evidence key (local hash); divergence -> recheck -> flag_link once, use logged; agreement -> unflag. Never moved. Amends people-and-accounts.md:58 ("re-checked on each import").
- P8 Failure: a people error gives state unresolved, logged (error code only), never refused in resolution (REL05-BP01 soft dependency). ADR rule added: a consumer granting access by person treats unresolved as fail-closed (transient error), unlinked per its access policy (BSRS ch. 8, OWASP Authorization).
- P9 Mode: off | dry_run | apply (ImportMode). dry_run resolves existing links read-only, decides first-seen accounts, writes nothing, logs people_caller_link_decided (verdict only), the OPA dry-run decision-log pattern. ADR line added (no request-path dry_run rule today).
- P10 Audit: a link or flag made during a request is audited with actor (machine, sre-bot, entrypoint:backstage), surface api, target the account, request_id correlating the caller (CloudTrail invokedBy/onBehalfOf, Kubernetes system: users). observability.md line added; an on-behalf-of field is TASK-191's.
- P11 idp_subject: not built. Backstage tokens carry sub and ent only; extra claims need the alpha userTokenClaimsExtensionPoint (Backstage 1.58+). The question goes to the Backstage owners with AC #7; AC #1 amended to sso_email.
- P12 GSI: by_email_key, hash email_key (S), KEYS_ONLY, own on-demand ceilings, the only index change in the apply (one GSI per UpdateTable); iam.tf /index/* line; dynamodb-create.sh adds it to an existing table; drift test; deployment.md:76 and people-and-accounts.md:161 updated.
- P13 authenticated: no new ADR line; authorization.md:109 already tolerates it until TASK-131, which cuts over on ActorReference.person (linked and active). Note added to TASK-131.
- P14 Inactive people: resolution attaches the linked person with active from the read it already makes; it does not unlink or flag (offboarding, people-and-accounts.md:58).
- P15 Link notice (gap): SP 800-63C-4 3.8 expects the subscriber notified when a federated identifier is linked or removed; no ADR rule; affects the Slack import too. Recorded as a gap, scoped into TASK-83.7 (link lifecycle), not built here (no channel to reach a person yet).

Steps (TDD):
1. Failing tests: test_security_person_link_marker.py, test_people_caller_resolve_link.py (linked, unlinked, ambiguous, non-ASCII, unconfirmed and lapsed source, concurrent first requests, divergence flag/unflag, failure -> unresolved, dry_run writes nothing, retry window, inactive person, plugin disabled -> no-op), test_security_linking_authenticator_wrap.py (off, refused token, machine actor never linked), people table declaration and local-script drift tests.
2. contracts/security PersonLink and ActorReference.person.
3. people: store (account claim read, non-Slack account write, email_key index query), linking service, settings (backstage_link_mode, caller_link_retry_seconds), api.py CallerResolver + provider (no-op when disabled), README.
4. server/security linking wrapper; server/services.py wiring.
5. terraform/dynamodb.tf, terraform/iam.tf, .devcontainer/dynamodb-create.sh, config/base.toml.
6. ADRs: people-and-accounts.md (per-request Backstage linking and re-check, retry window, idp_subject deferral, notice gap, no index line), platform-entrypoints.md (PersonLink as the marker), security.md (wrapper order, fail-closed rule for person-based grants), observability.md (request-time system actor), deployment.md:76. Gates: ruff, targeted tests, make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams; full mypy once under flock.

Task scope changes on approval: TASK-83.6 I2 note (superseded by P3); TASK-83.7 gains the link notice (P15); TASK-83.8 uses CallerResolver and PersonLink; TASK-131 cut-over reads ActorReference.person; TASK-165.2.5 maps unresolved to a transient error and unlinked to its refusal.

Blast radius at merge: one KEYS_ONLY GSI on sre_bot_people (online backfill of ~285 identity claims, free base-table reads) and one IAM line; the app ships with the mode off, so requests are unchanged. Rollback: one revert removes the code and the index.
Before the mode leaves off in production: the Google apply, AC #7 (Backstage owners' dated confirmation and its [[people.sso_email_sources]] entry), dry_run, then apply. TASK-165.2.5 serves declares in production only after apply.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.6 plan v2, human-approved): the per-request email lookup is this task's: a sparse GSI on the identity claims' email_key attribute ("v1:" + sha256 of the lowercased, trimmed email, written by the identity imports; api.py email_key() hashes the same way), terraform first with its iam.tf /index/* line, local copy and drift test; GSI hits are re-read by key, since a GSI is eventually consistent only and a miss proves nothing. A per-request link is re-checked by the next import, which flags it when its evidence matches more than one active identity. A Backstage issuer is marked eligible through [people] sso_email_sources ({platform, tenant, idp, allowed_domains, confirmed_on}) and lapses after [people] sso_email_reconfirm_days (365): a lapsed source makes no new link and flags none. Use api.py's sso_email decide() and recheck() so both platforms apply one rule. email_key is personal data: never logged or audited.

2026-12-17 (TASK-83.6 implementation decisions I1-I9, human-approved): export EmailKey (domain.py) and the sso_email decide()/recheck() rules from api.py here, with this first outside consumer; TASK-83.6 keeps them private. Emails are normalized by strip then lower(), ASCII only.

2026-12-18 (TASK-232): the http_request_completed access event never carries an email, email_key or person id. A linked caller is logged, if at all, on its own event.

2026-12-18: plan v2 approved by the human (P1-P15), task scope changes applied to TASK-83.6, 83.7, 83.8, 131 and 165.2.5. AC #1 is amended to sso_email only (P11): idp_subject for Backstage waits the Backstage owners' answer, asked with AC #7.

2026-12-18 implementation decisions before TDD (await the human): I1 GSI projection ALL, not KEYS_ONLY (records contract contracts/records/store.py:419-422 promises full items from an index query; hits still re-read by key for consistency). I2 CallerResolver as a core service; a CoreService may need ServiceResolver and gets the build-time container, used only while building. I3 states: mode off and errors give unresolved, a machine actor gets unlinked without a lookup. I4 the Backstage account claim stores no email or display name, only seen_at and, once linked, the evidence keys. I5 audit caller (machine, sre-bot, entrypoint:backstage) on surface api without a source address (the Authenticator sees only the token). I6 the retry window is an in-process dict pruned on write, no new dependency. Found: the [plugins.shared] people key never switches api.py (config/base.toml:484-485), so no no-op resolver is needed; the mode is the switch.

2026-12-18 OWASP/NIST review of I1-I6 (sources read 2026-12-18: NIST SP 800-63C-4 final, 800-63B-4, 800-53 r5 (OSCAL 5.2.0), Privacy Framework 1.1, SP 800-207, OWASP ASVS 5.0.0, Authorization/Logging/Logging Vocabulary cheat sheets, API4:2023, OIDC Core 5.1/5.7, EDPB 01/2025): revised implementation decisions I1-I9 await the human (see the session hand-off). Verified quotes: 63C-4 3.8 'The RP SHALL provide a notice to the subscriber when: A new federated identifier is added ... or ... removed'; 3.8.2 attributes 'sufficient to uniquely resolve the subscriber' and their use stated in the trust agreement; 3.4.1.1 identifiers derived from subscriber data 'in an irreversible, unguessable manner (e.g., using a keyed hash function with a secret key)'; EDPB 01/2025 a SHA-256 of a known identifier is re-identifiable, the transformation needs a secret the controller keeps. Access log retention 30 days (terraform/ecs.tf:92) is shorter than [audit] retention_days 90, so the audit record cannot rely on the access event for the source address.

2026-12-18 (human): I1-I9 approved; one PR unless a split is absolutely necessary (this task blocks Lane A's large-scale incident work). So the keyed email_key (I2) is folded in here instead of a TASK-83.21: PEOPLE__EMAIL_KEY_SECRET env_only SecretStr, its name in terraform/ssm.tf (placeholder set-outside-terraform counts as unset: no key is computed, the imports fail their run with a clear error, linking gives unresolved/disabled); email_key = 'v2:' + HMAC-SHA-256(secret, normalized email). No production record holds a v1 key (both imports still dry_run), so v1 is dropped, not migrated. Secret rotation is not built: it needs a new version prefix and a re-derive rule, added with the first rotation. Production apply of this task and of the Slack import waits TASK-83.7's link notice (I8). TASK-83.17 gains Backstage account retention by seen_at (I4).

2026-12-18 implementation (one dark PR): records contract RecordIndex.keys_only (fake answers keys only); people table by_email_key KEYS_ONLY GSI in terraform, iam.tf /index/* grant, dynamodb-create.sh and drift tests; EmailKeyer (v2 HMAC-SHA-256 under PEOPLE__EMAIL_KEY_SECRET, >= 32 chars, terraform placeholder = unset; imports fail with PEOPLE_EMAIL_KEY_UNCONFIGURED without it; name in terraform/ssm.tf, shaped value in bin/check_deploy_configuration.py); store identities_with_email_key (index query, re-read by key), account_claim, create_account_claim (no email, name or membership), mark_account_seen; contracts/security PersonLink (linked, inactive, unlinked, unresolved with reason) on ActorReference.person and email_verified; BackstageCallerResolver in people service.py (package shape allows no linking.py), exported as api.py CallerResolver/build_caller_resolver; audit entrypoint_caller; server/request_source.py context var set by the access log middleware; server/security/linking_authenticator.py outermost, wired as core services (a CoreService may need ServiceResolver: the building container); [people] backstage_link_mode, caller_link_retry_seconds, caller_link_retry_max_entries; ADRs people-and-accounts, platform-entrypoints, security, observability, deployment, cloud-portability; README. Verified: ruff clean; full mypy 28 errors in 8 files = main's baseline (none added); lint-imports 21 kept; settings-key-ownership, package-shape, test-seams, task-references OK; targeted tests 1092 passed plus 2270 route/boot/capability integration tests. Open: AC #6 (full pytest in CI; app/.env.example must be regenerated by the human, make env-example, since the agent may not touch it), AC #7 (human). Stays In Progress until both.

2026-12-18 (human, doc-11 Backstage ruling): deferred until the organisation can leverage Backstage. The implementation (ACs #1-#5 verified as above) is parked on branch task-83.16-backstage-people-shadow, pushed without a PR. To resume: rebase on main, regenerate app/.env.example (make env-example), rerun the gates, open the PR. Program-scope consequences: the Google apply no longer waits this task (the Google import rewrites a stored email_key that differs from the computed one, so the v1-to-v2 keyed switch re-keys every identity on its first run); the link-notice gate on the Slack import's apply (P15/I8, TASK-83.7 notes) stands and is carried into TASK-83.7's own PR, since these notes are only on this branch.

2026-12-18 (human): the deferral above is reversed. The Backstage ruling means Backstage blocks nothing, not that this code stays unmerged: the PR merges now with backstage_link_mode off (dark). Turning the mode to dry_run or apply stays behind AC #7 and TASK-83.7's link notice. The Google apply does not wait this PR (the import re-keys a differing email_key on its next run); once this PR deploys, the imports need PEOPLE__EMAIL_KEY_SECRET set.

2026-12-18 review of #2053 (security review and Copilot):
- PersonLink.flagged added (human): a flagged link keeps its person for display and audit but active_person_id is None, so person-based grants fail closed while SRE has not resolved the flag (security.md).
- EmailKeyer rejects a non-ASCII address before case folding (U+212A KELVIN SIGN lowercases to ASCII k).
- A claim whose person record no longer exists resolves unresolved(error) and logs people_caller_link_failed step=person.
- The per-request recheck reads the identities holding the token's key in the source tenant: the holder's (or its merge survivor's) identity must hold it, and the active match count feeds the ambiguity rule, so an identity email change or a second identity flags the link; a failed read is unresolved(error).
- Pushed back: the GSI's eventual consistency at first link; the IdP keeps a primary email unique per tenant, and the recheck on each later request flags an ambiguity once the index shows it.

2026-12-18: #2053 merged 18:29Z (5d2825c4) with every CI check green (tests, build, terraform-plan, CodeQL): AC #6 checked. Stays In Progress for AC #7 (the Backstage owners' dated confirmation, including that the token email is used for account resolution, and the idp_subject question) and H201 (PEOPLE__EMAIL_KEY_SECRET).

2026-12-18 (#2056 review): AC #6 reworded to the project's gate (CLAUDE.md: pre-existing failures are called out, not fixed). Its evidence is #2053's local run (full mypy 28 errors in 8 files, main's baseline, none added; lint-imports kept; see the implementation note above), not CI, which runs no mypy.
<!-- SECTION:NOTES:END -->
