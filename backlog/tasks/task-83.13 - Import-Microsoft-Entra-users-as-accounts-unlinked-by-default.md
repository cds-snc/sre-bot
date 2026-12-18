---
id: TASK-83.13
title: >-
  Import Microsoft Entra users as people with Entra identities once Entra is a
  trusted IdP
status: To Do
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T23:58:00Z'
labels:
  - identity
dependencies:
  - TASK-83.4
  - TASK-83.7
  - TASK-83.12
references:
  - decisions/people-and-accounts.md
  - https://github.com/cds-snc/sre-bot/issues/1623
parent_task_id: TASK-83
priority: medium
ordinal: 180000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build this when Entra is configured as a trusted IdP, alongside Google or instead of it. Until then it doesn't start (decisions/people-and-accounts.md, Accepted 2026-09-25).

It uses the same job shape as TASK-83.5. Each Entra user becomes a person with an identity keyed by (entra, tid, oid), with idp provenance. UPN and mail are attributes only; the pairwise sub is never used. A human who already has a Google identity starts as a second person, and a shared email only suggests a join in the TASK-83.7 flow. Teams accounts later link exactly through aadObjectId, which equals oid (idp_subject provenance).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Each Entra user in a configured trusted tenant becomes one person with an identity keyed by tid and oid, with idp provenance; UPN, mail and sub are never keys
- [ ] #2 Re-running creates no duplicates, and a renamed user keeps the same person and identity with updated attributes
- [ ] #3 A disabled or deleted Entra user marks its person inactive without deleting it
- [ ] #4 An Entra user sharing an email with a Google identity produces a suggested join in the TASK-83.7 flow, never a merged person
- [ ] #5 The job runs behind a setting that defaults to off and makes no writes to Entra
- [ ] #6 Full test suite, ruff and mypy pass
- [ ] #7 Entra B2B guests (userType Guest) are skipped by the import, and an Entra token's email claim is never used as sso_email evidence (the email comes from Microsoft Graph) (people-and-accounts.md, 2026-12-09 review)
- [ ] #8 A Teams account gets an idp_subject link only when its tenantId is a trusted tenant; a shared-channel member from another tenant stays unlinked (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.5): reuse capabilities/people/service.py IdentityImport with an ImportPolicy for (entra, tid): guests are DirectoryUser.is_guest (userType Guest), no org units (org_unit_path None); identity state lives on the claim and a person is inactive only when no identity stays active, so an Entra identity keeps a joined person active; add entra_import_* keys beside google_import_* in [people] (mode, interval, lease, max_deactivations, max_identities).

2026-12-17 (TASK-83.20, decision N1, human): Google non-human accounts are recognised by membership of configured Directory groups, not organisational units; the Entra import follows the same rule with its own group setting (Entra has no units).
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-10-28T14:15:00Z

---

2026-10-28: the membership side of a trusted Entra (Graph checkMemberGroups adapter in capabilities/directory) is TASK-174; build them together.

---
<!-- COMMENTS:END -->
