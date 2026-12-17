---
id: TASK-83.14
title: Offer self-service identity joins across IdPs, proved by signing in to both
status: To Do
assignee: []
created_date: 2026-09-25 19:43
updated_date: '2026-12-17T16:43:00Z'
labels:
  - identity
  - security
milestone: m-4
dependencies:
  - TASK-83.7
  - TASK-83.13
references:
  - decisions/people-and-accounts.md
  - https://github.com/cds-snc/sre-bot/issues/1624
parent_task_id: TASK-83
priority: low
ordinal: 281000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build only once a second IdP is trusted (TASK-83.13). decisions/people-and-accounts.md (amended 2026-09-25):
- The bot offers a join when a shared attribute suggests two people are the same human, when the person asks, or when they act from a platform tied to an IdP where their person has no identity.
- The person proves control by signing in to both IdPs in one linking flow. The bot is an OIDC relying party for this flow only, with state, nonce and PKCE.
- The older person survives. The other becomes a merged_into tombstone that still resolves.
- The join is recorded with verified provenance, audit-logged, and announced on the person's chat homes. The person's cached authorization verdict is discarded.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A join commits only after both ID tokens validate (signature, iss, aud, nonce) in one flow with state and PKCE; the subject comes from each token
- [ ] #2 The absorbed person becomes a merged_into tombstone that resolves to the survivor; identities, accounts and homes move in one atomic write, and the join records which ones moved
- [ ] #3 The join is recorded with verified provenance and an audit event, is announced on the person's chat homes, and discards the cached authorization verdict
- [ ] #4 The offer appears in each of the three trigger cases, and declining it changes nothing
- [ ] #5 Full test suite, ruff, mypy and lint-imports pass
- [ ] #6 The flow starts from a single-use, short-lived link issued to the resolved person, and its first step is a fresh sign-in to an identity that person already holds, matched by subject: a forwarded link opened by anyone else ends with nothing written; state, nonce and the S256 PKCE verifier are bound to the browser session that step sets, so a later step opened in another browser fails and writes nothing (forced linking) (people-and-accounts.md, 2026-12-09 review)
- [ ] #7 Each step stores its expected issuer and rejects a response from another (RFC 9207 iss or a redirect URI per IdP), redirect URIs match exactly, and each sign-in is fresh (prompt=login or max_age=0, auth_time checked) (people-and-accounts.md, 2026-12-09 review)
- [ ] #8 The person confirms both identities on one screen before commit; the join is announced on every chat home of both people and to the absorbed identity's email; a join that would add a privileged role commits only after SRE approves it (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.4 plan v1, human-approved): unjoin re-claims each moved identity or account with an UpdateRecord guarded on the survivor's person_id (Expected), as the soft-removal design writes claims; join records use sk join#<ISO-8601>#<absorbed id>.
<!-- SECTION:NOTES:END -->
