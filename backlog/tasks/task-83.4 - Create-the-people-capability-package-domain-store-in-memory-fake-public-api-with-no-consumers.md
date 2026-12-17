---
id: TASK-83.4
title: >-
  Create the app/capabilities/people/ capability (domain, store, in-memory fake,
  api.py, hookspecs) with no consumers
status: Done
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T17:06:00Z'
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
- [x] #1 app/capabilities/people/ exposes api.py with its Protocol, frozen Person, Identity and Account types and provider function; its hookspecs module lands once a hook has a consumer (plan D9, pluggy refuses an empty spec class); nothing else is imported from outside the package, and its README states the classification
- [x] #2 Claiming an identity or account already claimed by another person fails with a conflict and changes nothing
- [x] #3 Links can only be created or removed with a provenance value (idp, idp_subject, sso_email, admin), and every creation or removal emits an audit event through capabilities/audit/api.py
- [x] #4 No key uses an email, UPN, display name or Google OIDC sub; api.py exports no kind, role or permission field, as covered by tests
- [x] #5 The store's contract tests pass over the in-memory records store and DynamoDB local; consumers' tests use the store over InMemoryRecordStore as the in-memory fake (plan D8)
- [x] #6 The capability is declared by an entry point with an enablement key, registers at startup without import-time side effects, persists only through the records contract from the registry, and no feature imports it yet
- [x] #7 Full test suite, ruff, mypy and lint-imports pass
- [x] #8 A Person can be a merged_into tombstone that resolves to its survivor; provenance includes verified
- [x] #9 The README names its first feature consumer task (TASK-165.2 or TASK-83.9) and app/bin/baselines/package_shape.txt holds the capability's readme-consumers entry naming it (plugin-architecture.md capability test 1, amended 2026-11-06); its enablement key goes in [plugins.shared], which this task builds if no earlier cross-area capability did (plugins.md, product-scope.md, 2026-11-06)
- [x] #10 The store's RecordTable for sre_bot_people replaces the literal key in app/tests/unit/capabilities/people/test_people_table_declaration.py, so the drift test compares the declaration with terraform (key, indexes, expiry attribute, configured default name), per cloud-portability.md:33 (added 2026-12-17, TASK-83.3 plan D6, human)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
# TASK-83.4 plan v1: app/capabilities/people/ (domain, store, fake, api.py), no consumer

Status: **plan v1 D1-D15 and implementation decisions I1-I6 approved as recommended 2026-12-17 (human); implemented 2026-12-17** (Lane B, People unit; size exception for every TASK-83 subtask, human 2026-12-17).
Branch: `task-83.4-people-capability` from origin/main (da2f897e + #2028). Main carries #2035 (`write_atomically`) and #2036 (`sre_bot_people`).

## 0. Program-scope assessment (per decision)

Sources surveyed (four parallel surveys plus direct reads): every ADR in decisions/ (people-and-accounts.md in full; plugin-architecture.md, plugins.md, product-scope.md, cloud-portability.md, managed-content.md, reliability.md, deployment.md, observability.md, security.md, authorization.md, errors-and-http.md, operation-result.md, oncall.md, incident-coordination.md, workplace-systems.md, languages.md, i18n.md, migration.md, testing.md, configuration.md); doc-11, doc-15, doc-17..20, drafts 2/6/9/12/14/15; tasks 83, 83.2, 83.3 (plan D1-D10), 83.5-83.18, 119, 129, 146.1.x, 165.2 (plan v2) and 165.2.4-.7, 221.3.2, 221.4.1, 122, 37.6.1.1, 114.2/114.3; code on main (contracts/records/store.py incl. write_atomically, read through the GitHub API since the worktree predates #2035), capabilities audit, managed_content, webhooks, oncall, cloud_accounts; bin/new_package.py, check_package_shape.py, check_fake_coverage.py and baselines; online sources in section 7.

### D1. Which operations 83.4 ships (anti-dead-code vs "serve later rows without rework")
- ADR: plugin-architecture.md:165 and migration.md rule 3 let a capability land before its queued first consumer; cloud-portability.md:23 "capabilities are never built speculatively". No ADR lists the operations: **gap**, filled by the ACs and the queued consumers.
- Prior: audit and managed_content shipped only the operations their first consumer called (TASK-122, 178.2).
- Upcoming: 83.5 creates people from identities and resolves identities; 83.6 links accounts (sso_email) and imports unlinked accounts with aliases; 83.16 resolves accounts and links on first request; 83.7 unlinks, flags/resolves, joins; 83.14 joins and unjoins; 83.9/83.10 read homes; 83.17 scrubs; 83.18 time zone; 165.2.7 reads persons by id.
- Recommendation: ship the operations the ACs test, each with a queued caller:
  - `create_person(caller, identity, profile) -> Person` (83.5): person item + identity claim (`MustNotExist`) + `idp` link, one atomic write.
  - `link_identity(caller, person_id, identity, provenance)` and `link_account(caller, person_id, account, provenance)` (83.6, 83.7, 83.16).
  - `unlink_identity(...)` and `unlink_account(...)` with a provenance (AC #3; 83.7).
  - `get_person(person_id)`, `person_for_identity(identity)`, `person_for_account(account)`, each following `merged_into` (AC #8; 83.5, 83.16, 165.2.7).
  - `links(person_id)`: a person's current identity and account links (83.7, 83.14).
  Deferred to their first writer (scope notes added, section 6): homes (83.6 sets the chat home; 83.9 reads calendar), unlinked account claims and aliases (83.6), the flagged state (83.6), deactivation and profile refresh (83.5), join and unjoin writes (83.7/83.14), retention fields (83.17), working time zone (83.18), email lookup (83.6, index or Directory per 83.3 D3), per-tenant identity query (83.5/83.13). Each is additive: a new optional attribute or a new item under a reserved sort-key prefix, so no stored record or type changes shape.
- Scope changes: notes on 83.5, 83.6, 83.7, 83.17, 83.18 naming what each adds.

### D2. Person fields; ADR :42 vs :80 conflict
- ADR: people-and-accounts.md:42 puts profile attributes (display name, email, manager) from the primary identity on the person; :80 says "The person record holds identity and links only." **Conflict** (the :80 sentence is about kind and permissions).
- Prior: TASK-129 (Done) needs no role on the person; 83.5 AC #8 refreshes display name, email, manager.
- Upcoming: 83.5 writes the profile; 83.17 scrubs it (needs `inactive_since`, last administrative use); 83.18 adds `time_zone`.
- Practice: SCIM separates `id` from refreshed attributes (RFC 7643 §3.1); Auth0 keeps the profile on the primary user (section 7).
- Recommendation: `Person(id, status: PersonStatus{active, inactive}, primary_identity: Identity, profile: Profile, merged_into: str | None, created_at)`, `Profile(display_name: str | None, email: str | None)`. Manager waits for 83.5 (its Directory value is an email of another person; 83.5 decides whether it stores the email or resolves to a person id). ADR :80 reworded: "The person record holds identity, links and the refreshed profile attributes; no kind and no permissions."
- Scope changes: 83.5 note (manager, refresh); 83.17 note (`inactive_since`, last use); 83.18 note (`time_zone`).

### D3. Person id format
- ADR: :31 "stable, opaque, app-generated"; format **gap**. incident-management.md:32 likewise names no format.
- Prior: audit uses `uuid.uuid7()` (audit/store.py:46, sortable record ids); oncall, webhooks and records use `uuid4().hex`.
- Practice: RFC 9562 §8: a v7 id carries its creation time and "signal[s] the order of creation"; it advises v4 where that matters; v7's index locality does not help a hashed partition key (AWS partition-key guidance rates high-cardinality user ids good, says nothing on time-ordered ids). Python 3.14 has `uuid7()`; its monotonicity is per process, unlocked (3.14 source). ULID needs a dependency.
- Recommendation: `str(uuid.uuid4())` (canonical lowercase, 36 chars). A person id appears in records others read (incident members, audit), and a v4 reveals nothing about when someone was imported. Validated as a UUID on read.

### D4. Key formats and escaping
- ADR: none (**gap**); 83.3 D2 fixed `pk`/`sk` and the layout, leaving formats and escaping to 83.4.
- Prior: audit/store.py:70 and managed_content/store.py:37 build raw `f"{kind}#{id}"` with no escaping; their components are app-controlled.
- Practice: AWS sort-key guidance shows `a#b#c` hierarchies and does not address a delimiter inside a component; key limits are 2048 bytes (partition) and 1024 bytes (sort), UTF-8. Here tenants and subjects come from IdPs and platforms, so an escaping rule is needed.
- Recommendation: one private `keys.py` builds and parses every key. Each component is percent-encoded for `%` and `#` (injective, readable; Google ids, Entra GUIDs and Slack ids contain neither, so the stored form equals the raw value today); empty components are refused; the encoded key's UTF-8 length is checked against 2048/1024 with a `ValueError` before I/O. `idp` and `platform` are closed `StrEnum`s (`IdpKind{google, entra}`, `Platform{slack, teams, backstage}`), validated strictly at construction and read tolerantly per cloud-portability.md (Persisted enum values). Layout exactly as 83.3 D2: `person#<id>`/`person`; `person#<id>`/`identity#<idp>#<tenant>#<subject>` and `account#<platform>#<tenant>#<account_id>`; claims `identity#<idp>#<tenant>`/`<subject>` and `account#<platform>#<tenant>`/`<account_id>`. `home#` and `join#` prefixes reserved for 83.6 and 83.7/83.14.

### D5. Removing a link without a delete in write_atomically
- ADR: :59 (removal audited; the removed identity no longer resolves); :40 (links stay for history); :77 (unjoin moves back exactly what the join recorded).
- Prior: #2035 (TASK-83.2 D2) offers `PutRecord` (`MustNotExist`, `Expected`) and `UpdateRecord`, **no delete**; 83.3 D8 put a guarded delete in 83.7.
- Upcoming: 83.4 AC #3 already needs removal; 83.7 unlink and flagged-link removal; 83.14 unjoin.
- Practice: the AWS uniqueness-constraint pattern deletes the old sentinel in the transaction; it does not state owner checks on the sentinel. A cleared owner field is the same guarantee without a delete.
- Recommendation: **soft removal**, no records-contract change. Unlink = one atomic write: `UpdateRecord` on the claim removing `person_id` with `expected={"person_id": <this person>}`, and `UpdateRecord` on the link setting `removed_at` and `removed_provenance`. A claim item without `person_id` is an unclaimed (or, from 83.6, unlinked) account or identity. Linking puts the claim with `Expected({"person_id": None})`, which creates it or takes over a cleared one, and puts the link item unconditionally (the claim guard serialises); the person item is guarded by an `UpdateRecord` (`updated_at`) with `expected={"merged_into": None}`, so a tombstone or missing person refuses. Link history stays in the person's partition (a handful of items per person).
- Scope changes: **83.7 drops "guarded delete in write_atomically"** (soft removal covers unlink and flagged-link removal); 83.3 D8's cascade note is superseded; 83.14 note: unjoin re-claims with `Expected` on the survivor's id.

### D6. Conflict outcome and its code
- ADR: :114 "fails with a conflict and writes nothing", no code (**gap**). errors-and-http.md:25/:62 map `WRITE_CONFLICT` to 409.
- Prior: domain conflict codes exist (`INCIDENT_RECORD_CONFLICT`, `STATUS_UPDATE_CONFLICT`); `write_atomically` reports a conflict as success with `WriteConflict(index, reason)`.
- Upcoming: 83.16 must tell "claimed by another person" from a transient failure on concurrent first requests; 83.7's admin route maps it to 409.
- Recommendation: new `ErrorCode.ALREADY_CLAIMED`, `PERMANENT_ERROR`, returned when the claim write's `WriteConflict` is on the claim; a guard failure on the person item returns `NOT_FOUND` (missing or tombstone). Re-linking the same identity or account to the **same** person is an idempotent success with no new audit event (re-read the claim after an `EXISTS`/`GUARD` conflict, per the contract's retry note). `TRANSIENT_ERROR` passes through.

### D7. Audit of link changes (AC #3)
- ADR: :59, :115; observability.md Audit records (actor kind/issuer/subject, action `<root>.<entity>.<verb>`, after the commit).
- Prior: 37.6.1.1 made `AuditCaller` the first argument of an audited service; managed_content/service.py records through `build_audit_trail`.
- Upcoming: 83.5 passes a job caller (`AuditSurface.JOB`; its machine actor is 83.5's to name); 83.7 and 83.16 pass the API/chat caller.
- Recommendation: every write takes `AuditCaller` first; events `people.link.create` and `people.link.remove`, target kind `identity` or `account` with the key as id and the person id in the event context, provenance recorded; `create_person` records `people.person.create` plus its `idp` link event. A failed audit record after a committed write is logged at ERROR and the write's result stands (managed_content precedent).

### D8. The in-memory fake (AC #5)
- ADR: cloud-portability.md:22-23 (a capability Protocol facing an external system has a fake; a fake only with a consumer). check_fake_coverage.py covers a capability Protocol only when a class under its `adapters/` implements it.
- Prior: audit and managed_content stores run over `RecordStore` and are tested on `InMemoryRecordStore`; oncall's directory-facing lookup has `adapters/in_memory.py`.
- Recommendation: the people store depends only on the records contract, so the fake **is** the store over `InMemoryRecordStore` (`build_in_memory_people()` in the package's test-facing provider), not a second dict implementation that could drift. One contract suite runs on the store over `InMemoryRecordStore` (unit) and over DynamoDB local (integration `any_record_store` fixture). AC #5 reworded: "The store's contract tests pass over the in-memory records store and DynamoDB local; consumers' tests use the store over `InMemoryRecordStore`."

### D9. Hookspecs (AC #1)
- ADR: plugin-architecture.md:94 and people-and-accounts.md:82 name "its hookspecs" in the public surface. No queued task names a people hook (83.7's verdict discard and 83.14's announcements are the first candidates). pluggy refuses a spec class with no hookspec (`add_hookspecs` raises when it finds none), so an empty module would be registered dead code or not registered at all.
- Prior: audit, managed_content and cloud_accounts ship no hookspecs; webhooks has them for its consumers.
- Recommendation: no hookspecs module in 83.4. people-and-accounts.md:82 and AC #1 read "plus its hookspecs once a hook has a consumer"; plugin-architecture.md:94 gains "(when it has hooks)". 83.7 note: the verdict-discard hook, if the authorization cache needs one, lands there.

### D10. Account moves from oncall (2026-11-16 ruling)
- ADR: oncall.md:16/:65 ("shaped as TASK-83.4 specifies"); people-and-accounts.md:47 (tenant per platform).
- Prior: TASK-146.1.1 built `Account(platform, tenant: str | None, account_id)` in oncall/domain.py:54; rotations build `Account("slack", None, member_id)` (adapters/rotations.py:198) because the rotation file names no team. **Conflict** with :47.
- Recommendation: move `Account` verbatim to people/domain.py, exported from people/api.py; oncall/domain.py imports it and oncall/api.py keeps exporting the same object (no oncall caller changes); importers in tests repointed. `tenant` stays `str | None` for that source; the people store refuses a tenantless account with `ValueError` before I/O (a claim key needs the tenant). `platform` stays `str` on `Account` in this move (oncall passes constants); the store validates it against `Platform`. Separate commit (move, then new API), counted once.
- Scope changes: note on TASK-221 follow-ups: rotation members gain their team id before 83.x resolves them to people.

### D11. Import-linter layer
- Code: pyproject.toml capability-layers `ai_writing | oncall | webhooks` / `cloud_accounts | managed_content` / `audit`. oncall imports people.api (D10); people imports audit.api.
- Recommendation: people joins the middle layer (`cloud_accounts | managed_content | people`) and the capability-api-only and protected-plugins lists.

### D12. Plugin, settings, production impact
- ADR: plugins.md:43/:47 (key switches only plugin.py; shared key in `[plugins.shared]`), product-scope.md:33; settings-singleton skill; configuration.md:53 (table name on the owning slice).
- Prior: audit, cloud_accounts, managed_content are `= true` in `[plugins.shared]` with a `register_requirements` hookimpl.
- Recommendation: entry point `people = "capabilities.people.plugin"`; `[plugins.shared] people = true` in base.toml; `PeopleSettings` (`[people]`, `table_name = "sre_bot_people"`) in people/settings.py, default in code, no production.toml line; provider `build_people(services)` resolving `RecordStore` from the registry.
- Production impact: the image loads one more plugin at boot (import only, no I/O, no hookimpl beyond requirements); nothing calls the store, no item is written. A plugin import failure aborts boot (TASK-110), caught by CI's boot tests. No terraform, IAM, SSM or env-name change, so **bin/deploy-checks.zsh does not apply**; the deploy is confirmed by /version. No table or index added, so the task-role policy headroom is unchanged (not checked).

### D13. Generator and shape check (AC #9)
- ADR: plugin-architecture.md:86-90/:165, migration.md rule 3, package_shape.txt header (the one planned addition).
- Code: new_package.py:281 refuses a capability with no existing `features/` consumer; its message at :293 still names TASK-83.4 as the builder of `[plugins.shared]` (stale: TASK-122 built it), listed in task_references.txt:10.
- Recommendation: add `--planned-consumer TASK-<id>` (capability form, requires `--area`): writes the README's Feature consumers line as a planned consumer and appends `capabilities/<name>:readme-consumers  # TASK-<id> ...` to the baseline. Generate people with `--planned-consumer TASK-165.2.7 --area shared --classification supporting --settings` (members are persons; doc-15 row 4). Fix the :293 message and drop task_references.txt:10. AC #9's "which this task builds if no earlier capability did" is satisfied by TASK-122's table.
- Lane A notice: app/bin/new_package.py and its baseline are shared tooling; a doc-11 line is added before the edit.

### D14. ADR edits in this PR
- people-and-accounts.md: :22 (package exists, empty until 83.5; the atomic-write clause goes); :80 (D2 wording); :82 (D9); :106 (cost met by #2035, reworded as done); Migration :131 "no `app/capabilities/people/` package" removed; Changes entry 2026-12-17.
- managed-content.md:44: "which the records contract does not offer" becomes "which the records contract offers since TASK-83.2 (`write_atomically`)"; the Limit sentence's "with no transaction" is reworded so the set check may use a marker item.
- plugin-architecture.md:94 (D9); :27 "No entry points are declared yet; plugin discovery walks app/packages/" is stale (plugins.md:17/:30): proposed fix in this PR, one line.
- Not touched: incident-management.md:36 (Lane A's, already handed over).

### D15. RecordTable drift (AC #10)
- ADR: cloud-portability.md:33. Prior: tests/unit/capabilities/audit/test_audit_table_declaration.py compares `audit_table(...)` with the terraform resource.
- Recommendation: `people_table(PeopleSettings().table_name)` replaces the literals `"sre_bot_people"`, `"pk"`, `"sk"` in test_people_table_declaration.py; the test asserts the declared indexes are empty and the store writes no expiry attribute, matching terraform's none.

## 1. Ordered steps (TDD; failing tests first in each step)
1. Generator: `--planned-consumer` (tests in tests/unit/bin/test_bin_new_package_*.py), stale message, task_references baseline.
2. Generate `capabilities/people` (README Classification supporting; planned consumer TASK-165.2.7); baseline entry; entry point; `[plugins.shared] people = true`; import-linter lists.
3. Move `Account` (commit of its own): people/domain.py, re-exports, test imports repointed.
4. Domain: `Identity`, `IdpKind`, `Platform`, `Provenance{idp, idp_subject, sso_email, admin, verified}`, `PersonStatus`, `Profile`, `Person`, `Link`; validation tests.
5. keys.py: build/parse, escaping, length limits; round-trip tests.
6. settings.py, `people_table`, drift test (AC #10).
7. Store: create, link, unlink, reads with tombstone following; audit events; error code `ALREADY_CLAIMED` registered.
8. api.py (Protocol `People`, types, `build_people`), provider wiring, plugin.py `register_requirements`.
9. Contract suite on InMemoryRecordStore (unit) and DynamoDB local (integration).
10. ADR edits (D14); task notes (section 6).
11. Gates: ruff, targeted tests, `make` checks via `uv run --no-sync` (import contracts, settings key ownership, package shape, test seams, fake coverage, task references), full mypy once under the lock.

## 2. AC traceability
| AC | Steps | Tests |
| --- | --- | --- |
| #1 api.py surface, README | 2, 8, (D9 rewording) | test_people_api_surface.py; package-shape check |
| #2 claim conflict writes nothing | 7, 9 | test_people_store_claim.py (conflict, same-person idempotent, concurrent) |
| #3 provenance + audit on create/remove | 4, 7 | test_people_store_link.py, test_people_store_unlink.py |
| #4 no email/UPN/name/OIDC-sub key; no kind/role/permission | 4, 5, 8 | test_people_keys_build.py; test_people_api_surface.py (field names) |
| #5 fake = contract tests | 9 (D8 rewording) | tests/integration/capabilities/people/test_people_store_conformance.py |
| #6 entry point, key, no import side effects, records via registry, no feature import | 2, 8 | test_people_plugin_registration.py; lint-imports |
| #7 gates | 11 | ruff, targeted, mypy, lint-imports; full pytest in CI |
| #8 tombstone resolves, verified provenance | 4, 7 | test_people_store_resolve.py (seeded stored layout, one hop, cycle refused) |
| #9 planned consumer, baseline, [plugins.shared] | 1, 2 | test_bin_new_package_planned_consumer.py; check-package-shape |
| #10 RecordTable drift | 6 | test_people_table_declaration.py |

## 3. Test matrix
- Happy: create person (three items written, audit events), link account by sso_email, resolve by identity/account, list links.
- Boundary: `#` and `%` in tenant and subject round-trip; key at 1024 bytes accepted, over refused; tenantless account refused; unknown stored idp read tolerantly (link skipped and logged).
- Failure: identity claimed by another person (ALREADY_CLAIMED, nothing written); link to a tombstone or missing person (NOT_FOUND, nothing written); unlink by a person that does not hold the claim (conflict, nothing written); transient error passes through; audit failure after commit logged, result success.
- Idempotency: same person re-links: success, no second audit event. Re-link after unlink takes over the cleared claim.
- Tombstone: A merged_into B resolves to B; a cycle or chain beyond the bound returns an error, logged.

## 4. Assumptions and doubts
- Verified 2026-12-17: pluggy's `add_hookspecs` raises `ValueError: did not find any ... hooks` for a class with no hookspec (D9).
- `Expected({"person_id": None})` on a put creates or takes over a cleared claim: stated in store.py's `Expected` docstring on main; the contract suite proves it on both stores.
- The worktree's files are read on main after the branch switch (the 83.3 branch predates #2035).
- The audit after-commit failure policy is managed_content's: re-read service.py on the branch.

## 5. Blast radius and rollback
One plugin import added at boot; no consumer, no data written. A single `git revert` restores the previous image; the table is untouched. No ordering constraint (the table exists since #2036).

## 6. Domain-model evolution
Scenarios: (1) Google-only org, one identity and one Slack account per person; (2) Google and Entra in parallel, one human, two people until a join; (3) Slack Enterprise migration changes a user id (alias, 83.6); (4) departed person (inactive, scrubbed later, references resolve); (5) wrong sso_email link removed by SRE and re-linked to the right person; (6) join then unjoin.
Cardinality: person→identities 1..n (n per IdP); person→accounts 0..n; identity→person exactly 1 (claim); account→person 0..1 (unlinked allowed); person→home 0..1 per kind; person→merged_into 0..1 (chains followed, bounded).
Edge cases: (5) needs history and a takeover of a cleared claim (D5); (3) needs alias items in the claim partition (reserved, 83.6); (6) needs the join record of what moved (`join#`, 83.14); (4) needs profile separable from keys (D2).
Cascade notes to add: 83.5 (deactivation, profile refresh, manager, job actor), 83.6 (homes, unlinked claims, aliases, flagged, email lookup), 83.7 (no guarded delete; soft removal; verdict hook if needed), 83.14 (unjoin re-claim via Expected), 83.17 (inactive_since, last use), 83.18 (time_zone), 221 follow-up (rotation members' team id).

## Size
About 650 production lines in about 14 files (domain, keys, store, api, plugin, settings, providers, README, generator, Account move, base.toml, pyproject, codes.py) plus ADR lines. Size exception for every TASK-83 subtask (human, 2026-12-17). Two commits: the Account move, then the rest.

## 7. Sources (read 2026-12-17)
- RFC 9562 §5.7, §6.12, §8: https://www.rfc-editor.org/rfc/rfc9562.html (no hash-partition guidance).
- Python 3.14 uuid: https://docs.python.org/3.14/library/uuid.html (monotonicity per process, no thread note).
- DynamoDB partition keys: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html (nothing on time-ordered ids).
- DynamoDB sort keys: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-sort-keys.html (no escaping rule).
- DynamoDB key limits: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.NamingRulesDataTypes.html
- Unique constraints with transactions: https://aws.amazon.com/blogs/database/simulating-amazon-dynamodb-unique-constraints-using-transactions/ (no owner check on the sentinel, no limit discussion).
- TransactWriteItems: https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_TransactWriteItems.html
- Auth0 account linking: https://auth0.com/docs/manage-users/user-accounts/user-account-linking
- Entra ID token claims: https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference
- SCIM RFC 7643 §3.1: https://www.rfc-editor.org/rfc/rfc7643.html

## 8. Implementation decisions before TDD (approved as recommended 2026-12-17, human)
- I1 Audit target of a link event. AuditEvent has no context field (observability.md Audit records: target kind, id, revision; reason is the caller's stated reason). Recommend target kind `person_link`, id `<person_id>/<link sort key>` (managed_content's composite `scope/item_id` precedent); provenance lives on the stored link (kept after removal, D5), so the record identifies it; `reason` stays the caller's (83.7's SRE reason). create_person: `people.person.create` target `person`/<id>, then its link event.
- I2 Refusals audited: a claim conflict or a link to a missing or merged person records outcome `refused` with its code (observability.md:59 "every other refusal ... conflict ... is an audit record with outcome refused"; managed_content/service.py:408). A transient store failure records `failed`.
- I3 Unlinking what the person does not hold (no link, or the claim held by someone else): `NOT_FOUND`, nothing written, audited `refused`.
- I4 Following `merged_into` is bounded by a typed setting `[people] max_merge_hops` (default 5, 1..20; configurable-policy rule, not a constant). A longer chain, a cycle or a stored person the reader cannot map returns `PERMANENT_ERROR` with a new `PERSON_RECORD_UNREADABLE`, logged with ids only (INCIDENT_RECORD_UNREADABLE and STATUS_UPDATE_UNREADABLE precedent).
- I5 Generator: `--planned-consumer TASK-<id>` excludes `--consumer` and needs `--area`; the README line reads `- planned: TASK-<id>`; the baseline line is `capabilities/<name>:readme-consumers` under a `# TASK-<id> ...` group comment.
- I6 The People Protocol is async (audit, managed_content, oncall precedent); each store call runs in `asyncio.to_thread`.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-09-25 (people-and-accounts.md amendment): the domain also needs verified link provenance and a merged_into tombstone on Person, so a merged person still resolves to its survivor. The join flow itself is TASK-83.14.

2026-11-09 (TASK-114.3 plan): 114.3 does not add a planned-consumer option; this task's plan adds it to the generator (with the readme-consumers baseline entry under the migration.md rule 3 named expand-step exception). The layout options it needs (--hookspecs, --service, --adapters) come from 114.3.

2026-11-16 (TASK-146.1 rulings, human): the on-call capability ships Account(platform, tenant, account_id) in capabilities/oncall/api.py shaped as this task specifies, inside OnCallPerson(email | None, account | None). This task moves Account to capabilities/people/api.py and repoints oncall to import it (a capability may import a lower capability's api, plugin-architecture.md:39).

2026-12-17 (TASK-83.3 plan, human-approved): the table is sre_bot_people keyed pk/sk (S), no index, no TTL. Layout input (formats and escaping are this task's): person pk=person#<id> sk=person; links pk=person#<id> sk=identity#<idp>#<tenant>#<subject> / account#<platform>#<tenant>#<account_id>; homes sk=home#<kind>; join records sk=join#<ISO-8601>#<absorbed id>; identity claims pk=identity#<idp>#<tenant> sk=<subject>; account claims (also unlinked, aliases with alias_of) pk=account#<platform>#<tenant> sk=<account_id>. A claim is write_atomically of Put claim (MustNotExist) + Put link (MustNotExist). Also here: decisions/managed-content.md:44 ('a marker item in a transaction, which the records contract does not offer') is stale after #2035 (TASK-83.2); and people-and-accounts.md :22's atomic-write clause and :106.

2026-12-17 (plan v1 D1-D15 approved as recommended, human): AC #1 and #5 reworded (D9 no hookspecs until a hook has a consumer; D8 the fake is the store over InMemoryRecordStore). Branch task-83.4-people-capability from origin/main.

2026-12-17 implementation decisions I1-I6 approved as recommended (human). Implemented on task-83.4-people-capability: bin/new_package.py --planned-consumer (generated people with --area shared --classification supporting --planned-consumer TASK-165.2.7 --settings; baseline entry capabilities/people:readme-consumers; stale [plugins.shared] message rewritten, task_references lines for TASK-83.4 and TASK-122 removed); capabilities/people (api.py People Protocol with create_person, link, unlink, get_person, person_for, links; domain.py with Account moved from oncall, which imports and re-exports it; store.py RecordPeople with the key layout, soft removal, merge following bounded by [people] max_merge_hops; settings.py; providers.py); ErrorCode ALREADY_CLAIMED and PERSON_RECORD_UNREADABLE; capability-layers middle layer and capability-api-only lists; ADR edits people-and-accounts.md (:22, :80, :82, :106, Migration, Changes), managed-content.md:44, plugin-architecture.md (:27, :94, Changes). Deviations from plan v1: link and unlink take an Identity | Account target (one method each instead of per-kind pairs) and person_for replaces person_for_identity/person_for_account; the key functions live in store.py, since the package layout table has no keys.py (as audit and managed_content keep keys in their stores); one commit, not two. Gates: ruff clean; lint-imports 20 kept; check_fake_coverage, check_settings_key_ownership, check_package_shape, check_test_seams, check_task_references, check_runtime_imports and check_deploy_configuration (production ssm, local codespaces) OK; targeted tests 2,354 passed then the lifespan plugin-list test updated (3 passed), people + generator + codes 208 passed; full mypy 28 errors in 8 files (main's baseline, none in touched files; tmp/task-83.4/mypy.txt). Full pytest runs in CI. Mutation check: dropping the claim guard fails 6 contract tests; dropping the unlink claim guard is not caught while stored invariants hold (the link guard refuses first).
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

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
app/capabilities/people/ exists with no consumer: People Protocol (create_person, link, unlink, get_person, person_for, links), frozen domain types with Account moved from oncall, a store on sre_bot_people that claims each identity or account for one person in one atomic write, removes links softly, audits every write and follows merged tombstones up to [people] max_merge_hops; the store over InMemoryRecordStore is the fake, with one contract suite over in-memory and DynamoDB (moto). Generator --planned-consumer, people in [plugins.shared], error codes ALREADY_CLAIMED and PERSON_RECORD_UNREADABLE, ADR edits. Gates: ruff, lint-imports, make checks, targeted tests, full mypy at baseline; full pytest in CI.
<!-- SECTION:FINAL_SUMMARY:END -->
