---
id: TASK-83.5
title: >-
  Import Google Directory users as people with Google identities, using a
  scheduled, read-only job
status: Done
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T19:27:00Z'
labels:
  - identity
dependencies:
  - TASK-83.4
  - TASK-119
  - TASK-64
references:
  - decisions/people-and-accounts.md
  - app/infrastructure/directory/provider.py
  - decisions/observability.md
  - https://github.com/cds-snc/sre-bot/issues/1629
parent_task_id: TASK-83
priority: medium
ordinal: 172000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Google is the trusted IdP today (decisions/people-and-accounts.md, Accepted 2026-09-25), so people are created from it. This job creates and refreshes a person for each Google identity, so later steps have people to link accounts to. The same job shape is reused for Entra when Entra becomes a trusted IdP (TASK-83.13).

It reads Google through the directory capability (app/capabilities/directory/api.py, moved by TASK-119) and writes only to the people table. The job is owned by the people capability. It registers through the register_background_jobs hookspec as a Tier-2 job with its schedule and lease TTL in the capability's settings slice, and takes its lease from the coordination contract (decisions/reliability.md).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Each active Directory user becomes one person with a google identity keyed by (google, customer id, Directory user id), with idp provenance; the OIDC sub and the email are never used as the key
- [x] #2 Re-running the job creates no duplicates; a renamed user (changed primaryEmail) keeps the same person and identity, with updated attributes
- [x] #3 A suspended or deleted Directory user marks its person inactive without deleting it, and a later user given the same email becomes a new person
- [x] #4 The job makes no writes to Google, runs behind a setting that defaults to off, and logs counts without personal data
- [x] #5 The job registers through the register_background_jobs hookspec from app/capabilities/people/ as a Tier-2 job with a lease; its body is idempotent when run twice
- [x] #6 Full test suite, ruff and mypy pass
- [x] #7 The job runs hourly by default, with the interval set in the people capability's settings slice
- [x] #8 Directory users in the organisational units configuration marks as non-human (shared mailboxes, the bot's delegated user) never become people, and the import reads only the profile attributes people-and-accounts.md names (display name, email, manager) (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v1 (2026-12-17), drafted against main 737ed333 (#2040 merged; production serves it). Status: pending human approval of P1-P15.

## 0. Program-scope assessment (decisions, each with ADR status, prior, upcoming, practice, recommendation)

P1. Identity state lives on the identity; a person is inactive when none of its identities is active.
- ADR: people-and-accounts.md:40 "an identity disabled or deleted at the IdP marks its person inactive": silent on a person holding identities in two IdPs (GAP, surfaces at TASK-83.13 / 83.14).
- Prior: TASK-83.4 PersonStatus ACTIVE/INACTIVE with no writer; claim item identity#<idp>#<tenant>/<subject> holds person_id (store.py:124).
- Upcoming: TASK-83.13 (Entra identities on the same person after a 83.14 join), TASK-83.7 sso_email "matches no active identity" (needs identity-level state).
- Practice: Entra provisioning disables per source object and reactivates on return (learn.microsoft.com/en-us/entra/identity/app-provisioning/how-provisioning-works); SCIM `active` is per resource (RFC 7643 §4.1.1; the RFC leaves its meaning to the provider).
- Recommend: the claim item carries `idp_active` and `idp_inactive_since`; the person item carries `status` and `inactive_since`, set inactive in the same atomic write when its last active identity goes. One IdP today makes the two equal. ADR edit: :40 reworded.

P2. Reactivation: a returning identity (unsuspended, unarchived, back in scope) reactivates the same person.
- ADR: GAP (:40 covers only the way out).
- Prior: none. Upcoming: TASK-83.17 scrubs profiles of inactive people; a reactivated person's profile is refreshed by the next run.
- Practice: Okta sets active=true on rehire (developer.okta.com/docs/concepts/scim/); Entra soft-deleted to active reactivates (how-provisioning-works).
- Recommend: same Directory user id coming back sets the identity and person active, clears inactive_since, audited people.person.reactivate. A new Directory id with a reused email stays a new person (AC #3, ADR :40, :14).

P3. What counts as disabled: suspended, archived, or absent from the full listing (deleted, moved out of scope). Guests and non-human OUs are skipped; a person already imported that falls into either is treated as absent.
- ADR: :39 skip rules (Entra guest named; Google guest not), :40 "disabled or deleted". Archived: GAP. Google guests: GAP (Google made guest accounts GA in March 2026 and "user.list will now include guests by default": workspaceupdates.googleblog.com/2026/03/introducing-guest-accounts.html; resource field `isGuestUser`, developers.google.com/workspace/admin/directory/reference/rest/v1/users).
- Practice: deleted users appear only with showDeleted for 20 days (developers.google.com/workspace/admin/directory/v1/guides/manage-users), so absence from the full listing is the durable signal. Search filters can lag up to 36 hours (guides/search-users), so filter in code, not with `query`.
- Recommend: list everything with no query; skip `isGuestUser` and configured OUs in code; archived counts as disabled. ADR edit: :39 names Google guests (`isGuestUser`), :40 names archived and absence.

P4. Mass-deactivation guard.
- ADR: GAP (reliability.md has no rule for sync jobs that deactivate).
- Practice: Entra Connect Sync stops an export above 500 deletes by default (learn.microsoft.com/en-us/entra/identity/hybrid/connect/how-to-connect-sync-feature-prevent-accidental-deletes); Entra app provisioning has an admin-set threshold that counts disables too (…/app-provisioning/accidental-deletions; that page states no default).
- Recommend: `[people] google_import_max_deactivations` (default 25, ge 0; per import, so TASK-83.6 and 83.13 get their own). Above it, or when the listing has zero kept users, the run applies creates and refreshes but no deactivation, logs `people_import_deactivation_guard` at WARNING with counts, and reports guard_tripped. A failed or partial listing (any page error, any malformed record: adapter google.py:480-497 fails the whole list) writes nothing. ADR edit: people-and-accounts.md gets the guard rule.

P5. Operator notice when the guard trips.
- ADR: GAP (observability.md has no operator-notice rule). Prior: the 2026-12-17 ruling on TASK-221.4.2 K15: operator-fixable faults are announced once in Slack; oncall built its own `failure_notice_channel`/`failure_notice_group` and Slack poster (capabilities/oncall/providers.py:85).
- Option A (recommended): 83.5 logs WARNING and the run report; a new small task builds a shared operator-notice port (one setting pair, claimed send) that oncall's notice and this guard both use. Apply mode is only turned on by a human config PR after the dry-run report, so the guard cannot trip before that task can land.
- Option B: give people its own Slack poster and notice settings as oncall did (a second copy; a Slack dependency in a capability whose ADR says chat surfaces are optional bindings).
- Scope change (A): create the operator-notice task (Lane B, after 83.5; id checked in both checkouts at creation).

P6. Manager stored as a person id, resolved inside the same IdP listing.
- ADR: :31 "records that refer to a human store that id, never an email" vs :42 lists manager among refreshed attributes, form unstated (GAP leaning to :31). Check :112 forbids email joins outside sso_email; this is not a cross-IdP join: Google's own relation value is the manager's primaryEmail (users resource `relations[].value`), resolved against the same tenant's listing to a Directory id, then to the claim.
- Prior: TASK-83.4 note "83.5 decides whether it stores the email or resolves to a person id".
- Practice: SCIM enterprise `manager.value` is the manager's resource id (RFC 7643 §4.3). Entra's manager is a directoryObject id (Graph user resource).
- Recommend: Profile.manager_id (person id or None). DirectoryUser.manager_email for Google; TASK-174 adds manager_user_id additively for Entra and the resolver prefers it. A manager outside the listing (guest, non-human OU, other tenant) leaves manager_id None and counts manager_unresolved. ADR edit: :42 says the manager is held as a person id.

P7. Run mode `[people] google_import_mode = off | dry_run | apply`, default off.
- ADR: incident-management.md:159 (off, dry_run, apply, one counts report per run); plugins.md:88 and reliability.md:59 forbid an `enabled` field in a slice, so a mode enum it is. configuration.md:197 deletes release toggles after a cutover: this is a standing operator switch (Entra later gets its own), not a release toggle.
- Prior: `[webhooks] upgrade_mode` (base.toml:567, plugin.py:98-115), `[incident_response] list_rebuild_mode` (base.toml:373). Practice: Entra Connect staging mode imports and computes without exporting (…/how-to-connect-sync-staging-server).
- Recommend: off registers nothing; dry_run reads and computes, writes nothing, logs the report; apply writes. Rollout: production.toml PR to dry_run, the human reads the report, then a PR to apply.

P8. Schedule and lease: `google_import_interval_minutes = 60` (AC #7, ge 15), `google_import_lease_ttl_seconds = 900`.
- ADR: reliability.md:80-86 (TTL from the job's slice; hold = min(TTL, interval - margin), margin 5 s, jobs/settings.py:25). Prior: TASK-64 register_interval(lease_ttl=…), webhooks upgrade_lease_ttl_seconds = 900.
- Recommend: register_interval(job_name="people.google_import", every=interval, lease_ttl=ttl), run_at_start False (first run one interval after boot, reliability.md:38).

P9. Non-human OUs: `[people] google_non_human_org_units: list[str]`, path-prefix match on whole segments, default empty.
- ADR: :39 names the rule, not the setting (GAP). configuration.md 2026-12-15 made AWS root/OU ids env_only because they map the organisation; Google OU paths are names of the same kind.
- Recommend: env_only (SSM in production), by the same reasoning; 83.5 only declares the field, so no SSM or terraform in this PR; the SSM name comes with the apply rollout PR. Alternative: a configuration-file value (simpler, public).

P10. Job machine actor: ActorReference(kind=MACHINE, issuer="sre-bot", subject="job:<job_name>"), AuditCaller(surface=JOB), via a helper `job_caller(job_name)` in capabilities/audit/api.py.
- ADR: observability.md:46-55 (machine kind, surface job) names no issuer/subject for a job (GAP). Prior: webhooks SNS actor issuer "aws-sns" (webhooks/service.py:1041); no JOB caller exists. Upcoming: TASK-83.6, 83.17, 83.15 (on-demand runs are audited with the requesting user, not the job), TASK-194 (inbound machine principals: different issuers), TASK-191 (catalogue).
- Recommend: the helper plus an observability.md line; TASK-191 scope note lists people.* events.

P11. Writes per run and the per-tenant identity query.
- ADR: cloud-portability.md:27 (read_all is not for this; a key read on the table's own partition is strongly consistent, :29). Prior: TASK-83.4 claim partition identity#<idp>#<tenant>.
- Recommend: one query on the claim partition (RecordQuery(partition=…, limit=google_import_max_identities+1)), failing the run past `[people] google_import_max_identities` (default 20000) rather than truncating. The claim item also holds `profile_fingerprint` (sha256 of a versioned tuple of display name, email, manager Directory id), so an unchanged user costs no person read and no write; the version prefix makes TASK-83.18's added attribute refresh every person once.

P12. Directory capability changes: DirectoryUser gains tenant_id, org_unit_path, archived, is_guest, manager_email (all defaulted, provider-neutral names; Entra maps tid, None, False, userType Guest, manager id later). list_users sends `fields=nextPageToken,users(id,primaryEmail,name(fullName,givenName,familyName),suspended,archived,isGuestUser,orgUnitPath,customerId,relations)` and nothing else changes (no query, customer id unchanged).
- ADR: workplace-systems.md:18 (capability api + adapter + fake), :41 (real tenant id). AC #8 data minimisation. Practice: partial responses (developers.google.com/workspace/admin/directory/v1/guides/performance).
- Recommend as stated; the fake learns the same fields and keeps its normalisation. The legacy list_users callers (modules/provisioning/users.py:46, modules/dev/google.py:77) read only mapped fields: unaffected.

P13. Tenant: the import's tenant is ConfiguredSystems.tenants()[GOOGLE] (contracts/workplace/configured_systems.py:18); a user whose customerId differs is skipped and counted; no configured Google tenant means the job is not registered and logs once at WARNING.

P14. Credentials and scopes: unchanged. The adapter's list_users already uses its user read scope; no new delegation scope. Known CONFLICT left to its owner: service-accounts.md:41 says Directory reads use the service account's own admin role, the code delegates to the tenant's delegated user (google.py:960); the parked Google credential chain (TASK-180.1 and siblings) resolves it.

P15. Where the code lives: capabilities/people/service/importer.py (IdP-neutral: takes (idp, tenant), DirectoryUser list, a skip policy; TASK-83.13 reuses it with an Entra policy), capabilities/people/entrypoints/google_import_job.py (run_google_import(scopes, *, mode) -> ImportReport, JOB_NAME), plugin.py hookimpl. TASK-83.15 calls the same run function under the same lease name scheduler:people.google_import.

Quota and volume: users.list max 500 per page, 2,400 queries/min/user/project (developers.google.com/workspace/admin/directory/v1/limits): N users cost ceil(N/500) calls per run, 24 runs a day (2,000 users: 4 calls a run, 96 a day). People table, per run: one partition query (N small items) always; apply writes only changes; the first apply writes N creates (3 items each, one transaction) plus one refresh each for those with a manager, and N audit records.

## 0b. Second pass (all ADRs, every touched surface, both lanes, siblings)
The draft already took P1 (identity-level state, from TASK-83.13 and 83.7), the versioned fingerprint (TASK-83.18) and the IdP-neutral importer with an exported run function (TASK-83.13, 83.15). The second pass changed:
1. Guard and size keys renamed per import (google_import_max_deactivations, google_import_max_identities): one shared key would couple TASK-83.6's Slack unlinks and TASK-83.13's Entra import to Google's numbers.
2. Manager on departure: the draft left it open; now None on the next refresh (resolved only against kept users), so TASK-83.17's scrub never meets a manager_id pointing at a person the IdP no longer lists as manager.
3. Lane A tasks (TASK-191, TASK-165.2.7) get a doc-11 line, not task edits: Lane B never touches Lane A's queue items.
4. Named overlaps: config/base.toml is also edited by Lane A's next code PR (TASK-34.1/34.3-34.5, [queue] section; different section, textual merge only); TASK-84 later edits the same Google adapter file.
5. Checked and unchanged: open PRs (#2000 uv.lock only; #1799 and #1415 a colleague's), TASK-128 (DirectorySettings untouched), TASK-85 (no scope change), TASK-194 (job actor issuer distinct from inbound principals), the shared ADR list (none edited, so no Lane A line needed for ADRs), package-shape baseline (people README names no feature consumer yet, baseline unchanged), task-references baseline (no task id in code).

## 1. Ordered steps

1. Directory domain (capabilities/directory/domain.py): DirectoryUser gains the P12 fields with defaults.
2. Google adapter (capabilities/directory/adapters/google.py): fields mask on users.list; map customerId, orgUnitPath, archived, isGuestUser, the first relations[type=manager].value (stripped, lowercased).
3. Fake (capabilities/directory/adapters/in_memory.py): accepts and returns the fields; manager email normalised like emails.
4. Audit helper (capabilities/audit/api.py, domain.py): job_caller(job_name) -> AuditCaller.
5. People domain (capabilities/people/domain.py): Profile.manager_id, Person.inactive_since, IdentityState (subject, person_id, active, inactive_since, fingerprint) internal.
6. People store (capabilities/people/store.py): read tolerant of the new attributes; identities_in(idp, tenant, max_items); set_identity_state(caller, identity, active, at) (claim + person in one write, guarded on person_id and merged_into); refresh_profile(caller, person_id, profile, fingerprint) (only when the identity is the person's primary identity); audit actions people.person.update, people.person.deactivate, people.person.reactivate (ids only, observability.md:59).
7. Settings (capabilities/people/settings.py, config/base.toml [people]): google_import_mode, google_import_interval_minutes, google_import_lease_ttl_seconds, google_non_human_org_units (env_only if P9 holds), google_import_max_deactivations, google_import_max_identities.
8. Importer (capabilities/people/service/importer.py): plan (pure: listing + identity states -> creates, refreshes, deactivations, reactivations, skips, manager resolution, guard) then apply (writes in order: creates, reactivations, refreshes, deactivations unless guarded); returns ImportReport.
9. Job entrypoint (capabilities/people/entrypoints/google_import_job.py) and plugin.py register_background_jobs hookimpl gated on the mode and a configured Google tenant; one structured log per run (counts, mode, duration_s).
10. Docs: capabilities/people/README.md and capabilities/directory/README.md; ADR edits in people-and-accounts.md (P1-P4, P6, P7, P9) and observability.md (P10). No shared ADR from the Lane A list is touched.
11. Task edits: TASK-83.13 and TASK-174 notes (P1, P6, P12, P15), TASK-83.15 (run function, lease name), TASK-83.17 (inactive_since present, import never counts as administrative use), TASK-84/85 stale paths to capabilities/directory (TASK-84 edits the same adapter file, other functions); create the operator-notice task (P5 A). Lane A's TASK-191 (people.* audit events) and TASK-165.2.7 (Person.status and inactive_since exist; inactive members' access) get a doc-11 line for Lane A, not a task edit (lane rule).

## 2. AC traceability
- #1 key (google, customer id, Directory id), provenance idp: steps 6, 8; tests importer_creates, store conformance.
- #2 no duplicates, rename keeps person: steps 6, 8, 11 (fingerprint); tests importer_idempotent, importer_rename.
- #3 suspended/deleted inactive, email reuse new person: steps 1-3, 6, 8; tests importer_deactivates (suspended, archived, absent), importer_email_reuse.
- #4 no Google writes, off by default, counts-only logs: steps 7, 9; tests job_register (off), importer_dry_run_writes_nothing, job_logs_counts_only.
- #5 hookspec, Tier-2 lease, idempotent: step 9; tests job_register, importer_idempotent.
- #6 gates: ruff, targeted tests, make checks, full mypy; CI full pytest.
- #7 hourly, interval in [people]: step 7, 9; test job_register_interval.
- #8 non-human OUs, guests, three attributes only: steps 2, 7, 8; tests importer_skips, google adapter fields mask.

## 3. Test matrix (app/tests/)
- unit/capabilities/directory/test_directory_google_adapter_operations.py (extend): mapping of each new field, missing fields default, manager relation absent or of another type, fields mask sent and covers every mapped key.
- unit/capabilities/directory/test_directory_in_memory_fake_behaviour.py (extend): new fields round-trip, manager email normalised.
- unit/capabilities/audit/test_audit_job_caller_build.py: machine actor, surface job, no source address.
- integration/capabilities/people/test_people_store_conformance.py (extend, in-memory and moto): identities_in returns states, past max_items fails; set_identity_state flips claim and person atomically, last active identity rule, guard on merged person; refresh_profile writes and audits only on change; tolerant read of old items.
- unit/capabilities/people/test_people_google_import_plans.py (pure plan): create, rename, suspended, archived, absent, reactivate, guest, non-human OU (prefix on whole segments), other tenant, email reuse with new id, manager resolved, manager new in the same run, manager unresolved, guard above limit, empty listing.
- unit/capabilities/people/test_people_google_import_runs.py (fakes: InMemoryDirectoryProvider, RecordPeople over InMemoryRecordStore, InMemoryAuditTrail): apply writes and audits with the job caller; second run writes nothing; dry_run writes nothing and reports the same counts; listing error writes nothing; log record holds counts only (no email, no name).
- unit/capabilities/people/test_people_import_job_register.py: off registers nothing; dry_run/apply register people.google_import with interval and lease TTL from settings; no Google tenant registers nothing.
- unit/capabilities/people/test_people_plugin_loads_entry_point.py (pinned surface, update :39).
- unit/capabilities/people/test_people_settings_load.py (extend): defaults, bounds, env names.

## 4. Assumptions and doubts
- No legacy list_users caller needs a field outside the mask: verify by reading modules/provisioning/users.py and modules/dev/google.py use of DirectoryUser.
- isGuestUser is returned under the default projection and admin view: verify against the users resource page and with a fake response test; if Google omits it for non-guests, absent means False.
- The people table is empty in production (83.4 has no consumer): verify with a read-only count (AWS_ENDPOINT_URL_DYNAMODB unset) before the apply PR, not before merge.
- One malformed Directory record fails the whole listing (google.py:480-497): kept fail-closed; a recurring failure shows as the job's single ERROR log.
- No consumer reads Person.status yet; 165.2.7 will (access of inactive members): stated in its notes.

## 5. Blast radius and rollback
- Merge: no production change. Mode defaults off, so the job is not registered although [scheduler] is on in production (production.toml:11-12). The directory field mask changes the legacy list_users response size only. No terraform, IAM, SSM, or env name renamed or removed: bin/deploy-checks.zsh does not apply.
- Rollout (separate PRs, human steps): production.toml google_import_mode = "dry_run" (plus the non-human OU SSM name if P9 env_only), read the report, then "apply". People writes only; webhooks holiday pause not affected.
- Rollback: mode off by a one-line revert; the code PR reverts with one git revert. People written in apply stay; the 83.4 reader is tolerant of the new attributes.

## 6. Domain-model evolution
Scenario matrix (Directory event -> identity / person): new member -> create active / create; rename -> refresh / refresh; suspended or archived -> inactive / inactive if no other active identity; deleted or out of scope -> same as suspended; unsuspended -> active / reactivate; new id with a reused email -> new identity / new person, old stays inactive; guest -> none; non-human OU -> none (or inactive if imported before); other tenant -> none; manager change -> refresh manager_id; manager leaves (absent, suspended, archived, out of scope) -> manager_id None on the next refresh, because it is resolved only against users kept in the current listing.
Cardinality: person 1..n identities (one per (idp, tenant, subject)), identity exactly 1 person, manager 0..1 person.
Compatibility: all new fields are additive with defaults; readers ship with writers in this PR; the fingerprint is versioned. Cascade: TASK-83.13, 83.15, 83.17, 83.18, 174, 191 notes (step 11).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-09-25 human decision: the import runs hourly by default, and the interval is configurable in the capability's settings slice. A run costs users ÷ 500 Directory list calls. Suspensions still take effect through authorization.md's 15-minute re-check, not through the import. The on-demand trigger and the per-change import are TASK-83.15, so this foundation slice doesn't wait for the authorization policy.

2026-12-17 (TASK-83.4 plan v1, human-approved): 83.4 ships create_person(caller, identity, profile) (person item + identity claim + idp link, one atomic write), person_for_identity and get_person. This task adds deactivation (status inactive, inactive_since if 83.17 needs it), the profile refresh, the manager attribute (decide: the Directory value is another person's email; store it or resolve it to a person id), the per-tenant identity query (claim partition identity#<idp>#<tenant>) and the job's machine actor for AuditCaller(surface job).

2026-12-17 (TASK-119): app/infrastructure/directory/ moved to app/capabilities/directory/. Import DirectoryProvider, the domain types and get_directory_provider() from capabilities.directory.api; the settings class is capabilities.directory.settings ([directory] and DIRECTORY__ unchanged); the Google adapter is capabilities/directory/adapters/google.py and the fake adapters/in_memory.py (InMemoryDirectoryProvider).

TASK-64 is Done (TASK-64.1 and 64.2): register the import through register_background_jobs with a lease_ttl. The directory capability is in the bottom capability layer, so capabilities.people may import capabilities.directory.api (contract r); the user fields the import needs (customer id, org unit, archived, manager) are added to its domain types and Google mapping in this task.

2026-12-17 human: plan v1 approved as recommended (P1-P15): P5 option A, the shared operator notice is TASK-231 (created, depends on 83.5); P9 the non-human OU list is env_only (SSM in production), declared here, its SSM name ships with the apply rollout PR.

2026-12-17 implementation decisions I1-I7 listed before TDD, pending the human: I1 store failures mid-run (transient stops the run, permanent per-user counted, report at WARNING); I2 last-active-identity check reads the person's links and their claims on the deactivation path only; I3 sync job wrapper with asyncio.run, Directory listing offloaded with asyncio.to_thread; I4 audit details carry changed attribute names and a deactivation reason, never values; I5 fingerprint over display name, email and the resolved manager person id, versioned, written with the refresh; I6 field mask on list_users only; I7 the env_only OU field regenerates app/.env.example with make env-example's module (agent does not read the file; human reviews its diff).

2026-12-17 human: I1-I7 approved as recommended; TDD started.

2026-12-17 implementation (TDD): directory DirectoryUser gains tenant_id, org_unit_path, archived, is_guest, manager_email; the Google adapter maps them and list_users sends a partial-response fields mask; the fake normalises manager_email. Audit: job_caller(job_name) in capabilities/audit/api.py. People: Profile.manager_id, Person.inactive_since, IdentityState; store identities_in (claim-partition query, PEOPLE_IDENTITIES_LIMIT_EXCEEDED registered), set_identity_active (claim + person atomically, person inactive only when no other identity is active), refresh_profile (fingerprint on the claim, profile only from the primary identity, audit reason lists changed names), create_person(fingerprint=). service.py IdentityImport (IdP-neutral, ImportPolicy), entrypoints/google_import_job.py (run_google_import, register_google_import_job), providers.build_google_import, plugin register_background_jobs. [people] google_import_* keys in base.toml (mode off); google_non_human_org_units env_only; app/.env.example regenerated (not read by the agent). Deviations from plan v1: service.py instead of service/importer.py (the package layout's service entry); plan-pure and run tests merged into test_people_google_import_runs.py; registration tests in test_people_google_import_job_registers.py; store tests in tests/integration/capabilities/people/test_people_store_import_writes.py; job_caller tests in test_audit_caller_validate.py. ADRs: people-and-accounts.md :39, :40, :42 and history; observability.md job actor and history. Gates: ruff clean; make checks (import contracts 21 kept, fake coverage, settings-key ownership, package shape, test seams, task references, deploy configuration production and local) OK; targeted suites 3658 passed (capabilities, bin, contracts, server, configuration, lifespan, legacy list_users callers, jobs); full mypy 28 errors in 8 files = main's baseline, none in touched files. Full pytest runs in CI on the PR (AC #6).

2026-12-17 #2041 Copilot review (3 findings, all fixed): the deactivation guard now needs at least one active kept member (an all-suspended or all-archived listing deactivates nobody absent); set_identity_active guards every other identity claim it reads (holder and idp_active as read) in the same atomic write, so a concurrent identity change is a WRITE_CONFLICT that writes nothing; a dry run counts the manager refresh that apply performs for people created in the same run (stand-in ids). Tests: test_a_listing_whose_kept_users_are_all_inactive_deactivates_nobody_absent, test_a_dry_run_writes_nothing_and_reports_what_it_would_write (dry and apply counts equal), test_another_identity_changing_during_a_deactivation_changes_nothing (in-memory and DynamoDB). Ruff clean, people suites 131 passed, mypy clean on touched files.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Scheduled, read-only Google Directory import into people, off by default (google_import_mode). DirectoryUser gains tenant, org unit, archived, guest and manager fields with a fields mask; job_caller audit actor; people store identities_in, set_identity_active (person inactive only when no identity stays active, reactivation), refresh_profile (fingerprint, manager as person id); IdP-neutral IdentityImport with skips (guests, other tenants, env-only non-human OUs), a deactivation guard and counts-only logs; Tier-2 hourly job via register_background_jobs. ADRs people-and-accounts.md and observability.md updated; TASK-231 created. Rollout by production.toml PRs (dry_run, then apply).
<!-- SECTION:FINAL_SUMMARY:END -->
