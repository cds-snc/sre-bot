---
id: TASK-83.4
title: >-
  Create the app/capabilities/people/ capability (domain, store, in-memory fake,
  api.py, hookspecs) with no consumers
status: To Do
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T16:09:00Z'
labels:
  - identity
dependencies:
  - TASK-83.1
  - TASK-83.2
  - TASK-83.3
  - TASK-108
  - TASK-109
  - TASK-110
  - TASK-114.2
  - TASK-122
references:
  - decisions/people-and-accounts.md
  - decisions/plugins.md
  - decisions/plugin-architecture.md
  - https://github.com/cds-snc/sre-bot/issues/1628
parent_task_id: TASK-83
priority: medium
ordinal: 171000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/people-and-accounts.md (Accepted 2026-09-25) and plugin-architecture.md fix the home: app/capabilities/people/. Its public surface is api.py (the Protocol, Person, Identity and Account types, and a provider function) plus its own hookspecs module; everything else is private. It persists through the records contract resolved from the service registry and never imports infrastructure/. It is declared by an entry point with an enablement key. Generate it with the package generator (TASK-114).

It is the first capability package under decisions/plugin-architecture.md. It owns the identity model:
- Person: an opaque, app-generated id, active or inactive, with a primary identity for profile attributes.
- Identity: (idp, tenant, subject). google uses the Directory user id; entra uses oid with tid.
- Account: (platform, tenant, account_id), with id aliases.
- Link: provenance is one of idp, idp_subject, sso_email or admin. A flagged state covers an sso_email link whose evidence diverged.
- Homes per service kind.
There is no person kind and no role or permission field; authorization is TASK-129.

Nothing consumes it yet, so it can merge without changing behavior.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 app/capabilities/people/ exposes api.py with its Protocol, frozen Person, Identity and Account types and provider function, plus a hookspecs module; nothing else is imported from outside the package, and its README states the classification
- [ ] #2 Claiming an identity or account already claimed by another person fails with a conflict and changes nothing
- [ ] #3 Links can only be created or removed with a provenance value (idp, idp_subject, sso_email, admin), and every creation or removal emits an audit event through capabilities/audit/api.py
- [ ] #4 No key uses an email, UPN, display name or Google OIDC sub; api.py exports no kind, role or permission field, as covered by tests
- [ ] #5 An in-memory fake passes the same contract tests as the RecordStore-backed store
- [ ] #6 The capability is declared by an entry point with an enablement key, registers at startup without import-time side effects, persists only through the records contract from the registry, and no feature imports it yet
- [ ] #7 Full test suite, ruff, mypy and lint-imports pass
- [ ] #8 A Person can be a merged_into tombstone that resolves to its survivor; provenance includes verified
- [ ] #9 The README names its first feature consumer task (TASK-165.2 or TASK-83.9) and app/bin/baselines/package_shape.txt holds the capability's readme-consumers entry naming it (plugin-architecture.md capability test 1, amended 2026-11-06); its enablement key goes in [plugins.shared], which this task builds if no earlier cross-area capability did (plugins.md, product-scope.md, 2026-11-06)
- [ ] #10 The store's RecordTable for sre_bot_people replaces the literal key in app/tests/unit/capabilities/people/test_people_table_declaration.py, so the drift test compares the declaration with terraform (key, indexes, expiry attribute, configured default name), per cloud-portability.md:33 (added 2026-12-17, TASK-83.3 plan D6, human)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-09-25 (people-and-accounts.md amendment): the domain also needs verified link provenance and a merged_into tombstone on Person, so a merged person still resolves to its survivor. The join flow itself is TASK-83.14.

2026-11-09 (TASK-114.3 plan): 114.3 does not add a planned-consumer option; this task's plan adds it to the generator (with the readme-consumers baseline entry under the migration.md rule 3 named expand-step exception). The layout options it needs (--hookspecs, --service, --adapters) come from 114.3.

2026-11-16 (TASK-146.1 rulings, human): the on-call capability ships Account(platform, tenant, account_id) in capabilities/oncall/api.py shaped as this task specifies, inside OnCallPerson(email | None, account | None). This task moves Account to capabilities/people/api.py and repoints oncall to import it (a capability may import a lower capability's api, plugin-architecture.md:39).

2026-12-17 (TASK-83.3 plan, human-approved): the table is sre_bot_people keyed pk/sk (S), no index, no TTL. Layout input (formats and escaping are this task's): person pk=person#<id> sk=person; links pk=person#<id> sk=identity#<idp>#<tenant>#<subject> / account#<platform>#<tenant>#<account_id>; homes sk=home#<kind>; join records sk=join#<ISO-8601>#<absorbed id>; identity claims pk=identity#<idp>#<tenant> sk=<subject>; account claims (also unlinked, aliases with alias_of) pk=account#<platform>#<tenant> sk=<account_id>. A claim is write_atomically of Put claim (MustNotExist) + Put link (MustNotExist). Also here: decisions/managed-content.md:44 ('a marker item in a transaction, which the records contract does not offer') is stale after #2035 (TASK-83.2); and people-and-accounts.md :22's atomic-write clause and :106.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-03T19:00:00Z

---

E4 coordination prerequisite: the roster uses person identities from this capability, with role-derived and manually added people. Do not add a temporary email, Google group, or Slack group expansion path. E4 waits on this capability before enabling person-based roster reads.

---

created: 2026-11-19T14:28:00Z

---

2026-11-19 (TASK-25.10.2 Q1/Q2, human): generate the people capability after TASK-114.6, so its entry point and contract (m) module are capabilities.people.plugin and api.py stays importable by features. Its [plugins.shared] key switches only the plugin module (surfaces, requirements, credential checks), never api.py; the capability is always present (platform/extension framing, ADR text with TASK-25.10.2).

---

created: 2026-12-08T18:53:00Z

---

2026-12-08 (TASK-122): the [plugins.shared] table exists with the audit key; people's key joins it (AC #9). Link events record through capabilities/audit/api.py build_audit_trail with an AuditEvent (observability.md Audit records).

---
<!-- COMMENTS:END -->
