---
id: TASK-83.16
title: Link Backstage callers to people at the HTTP entry point in shadow mode
status: To Do
assignee: []
created_date: '2026-12-09T19:06:00Z'
updated_date: '2026-12-18T00:10:00Z'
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
- [ ] #1 A Backstage caller's (issuer, entity ref) becomes one account (backstage, issuer, entity ref) and, on its first request, is linked with idp_subject when a trusted-tenant IdP subject claim matches exactly one imported identity (idp, tenant, subject), and a subject no import has read leaves it unlinked, else with sso_email when its email claim matches exactly one active identity in an allowed domain; otherwise it stays unlinked (tests)
- [ ] #2 ActorReference gains an optional person id; existing routes behave unchanged and an unlinked caller is never refused by resolution (tests)
- [ ] #3 Concurrent first requests for one account produce one account and one link (atomic claim), and the link's creation emits an audit event through capabilities/audit/api.py (tests)
- [ ] #4 When a later token's email diverges from the linked identity's email, the link is flagged for SRE and its use logged, never moved to another person (tests)
- [ ] #5 Machine principals never resolve to a person; resolution runs behind a setting that defaults to off (tests)
- [ ] #6 Full test suite, ruff, mypy and lint-imports pass
- [ ] #7 Human, before the setting is turned on in production: the Backstage owners confirm, dated, that sign-in goes only through the trusted IdP with a provider-verified email in allowed domains, with the guest provider and dangerouslyAllowSignInWithoutUserInCatalog disabled; configuration marks the issuer eligible for sso_email only with that confirmation (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.6 plan v2, human-approved): the per-request email lookup is this task's: a sparse GSI on the identity claims' email_key attribute ("v1:" + sha256 of the lowercased, trimmed email, written by the identity imports; api.py email_key() hashes the same way), terraform first with its iam.tf /index/* line, local copy and drift test; GSI hits are re-read by key, since a GSI is eventually consistent only and a miss proves nothing. A per-request link is re-checked by the next import, which flags it when its evidence matches more than one active identity. A Backstage issuer is marked eligible through [people] sso_email_sources ({platform, tenant, idp, allowed_domains, confirmed_on}) and lapses after [people] sso_email_reconfirm_days (365): a lapsed source makes no new link and flags none. Use api.py's sso_email decide() and recheck() so both platforms apply one rule. email_key is personal data: never logged or audited.

2026-12-17 (TASK-83.6 implementation decisions I1-I9, human-approved): export EmailKey (domain.py) and the sso_email decide()/recheck() rules from api.py here, with this first outside consumer; TASK-83.6 keeps them private. Emails are normalized by strip then lower(), ASCII only.

2026-12-18 (TASK-232): the http_request_completed access event never carries an email, email_key or person id. A linked caller is logged, if at all, on its own event.
<!-- SECTION:NOTES:END -->
