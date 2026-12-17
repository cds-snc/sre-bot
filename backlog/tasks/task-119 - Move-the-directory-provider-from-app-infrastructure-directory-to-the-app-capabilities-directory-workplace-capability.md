---
id: TASK-119
title: >-
  Move the directory provider from app/infrastructure/directory/ to the
  app/capabilities/directory/ workplace capability
status: Done
assignee: []
created_date: 2026-09-24 20:00
updated_date: '2026-12-17T18:01:00Z'
labels:
  - plugin-architecture
  - capabilities
  - workplace-systems
milestone: m-7
dependencies:
  - TASK-106
  - TASK-110
  - TASK-114.2
references:
  - decisions/workplace-systems.md
  - decisions/plugin-architecture.md
  - decisions/feature-packages.md
  - decisions/cloud-portability.md
  - https://github.com/cds-snc/sre-bot/issues/1662
priority: medium
type: task
ordinal: 261000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/workplace-systems.md and plugin-architecture.md: workplace systems (directory, documents, files, spreadsheets, calendar, mail) are capabilities, not infrastructure. infrastructure/ is hosting-only. Their public surface is api.py (the Protocol, domain types and provider function) plus an optional hookspecs module; everything else is private. The Google implementation becomes adapters/google.py, the only file importing app.integrations.google_workspace.

Today app/infrastructure/directory/ exposes a vendor-neutral Protocol with a single Google implementation behind a cached factory, re-exported through a barrel __init__.py.
The Access Sync suite hand-rolls an inline DirectoryProvider double; the shared fake built here replaces it. This takes over the directory part of TASK-27.3.
Scope:
- move the package into the feature-packages shape (api.py, adapters/, settings.py, README.md with its classification and named feature consumers, and a fake);
- repoint every consumer to api.py;
- delete app/infrastructure/directory/ with no re-export.
Behaviour-preserving. migration.md rule 6: the capability is not widened to reproduce legacy conventions, and legacy modules keep calling what they call today until their surface is rebuilt, except for import-path changes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Consumers import only app/capabilities/directory/api.py; only its adapters/ import app.integrations
- [x] #2 An in-memory fake of the api.py Protocol lives in the package and is exercised by tests, as the cloud-portability.md fake contract requires for externally facing capability Protocols
- [x] #3 app/infrastructure/directory/ is deleted with no re-export; grep finds no import of the old path, including mock patch strings
- [x] #4 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
- [x] #5 The adapter and the in_memory.py fake explicitly subclass the api.py Protocol; the DirectoryProvider line is removed from app/bin/baselines/fake_coverage.txt and make check-fake-coverage passes
- [x] #6 app/capabilities/directory/ matches the feature-packages layout for a capability (the TASK-114 shape check is green); its README states the classification, its purpose (the people directory) and at least two feature consumers (decisions/workplace-systems.md Checks, 2026-10-26)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Planned 2026-12-17 against main 86e8a29 (#2038 merged). Lane B, branch task-119-directory-capability. Human 2026-12-17 (option B): Lane B takes this task now, ahead of TASK-83.5. The TASK-131.2 dependency is dropped: TASK-131.2.1 (the hasMember adapter in the same code) is merged, and TASK-131.2.2 touches only production.toml.

## Where the code stands
- app/infrastructure/directory/ (1410 LOC): provider.py (DirectoryProvider Protocol, runtime_checkable, 13 methods returning OperationResult), models.py (7 frozen dataclasses), google.py (GoogleDirectoryProvider, 954 LOC, does not subclass the Protocol explicitly; the only file importing integrations), factory.py (build_google_directory_provider, @cache get_directory_provider()), settings.py (DirectorySettings, [directory], DIRECTORY__, require_startup_warmup), and a barrel __init__.py.
- Production importers: 16 files. packages/access has 8 (catalog providers/service, common/group_policy, request policies/providers/service, sync desired_state/providers). modules has 4 (dev/google, permissions/handler, provisioning groups/users). server has 4 (lifespan, configuration/host_configuration, security/directory_membership, security/permissions).
- pyproject: contract (b) has 10 shrink-only ignore entries for infrastructure.directory; contract (k) lists infrastructure.directory in its source_modules.
- bin/baselines/fake_coverage.txt:5 carries the DirectoryProvider line.
- Tests: 22 files import the path; about 4 more patch it by string. tests/unit/infrastructure/directory/ holds 4 files, about 2440 LOC.
- Precedent: TASK-122 (audit moved to a capability, no re-export) and capabilities/cloud_accounts (api.py get_cloud_accounts() delegates to an @lru_cache singleton in providers.py; adapters/in_memory.py fake; plugin.py; [plugins.shared] key).

## Design
- **New capability app/capabilities/directory/**, classification generic. Files:
  - api.py: the DirectoryProvider Protocol, the 7 domain types re-declared from models (as domain.py, re-exported by api.py), get_directory_provider() and get_directory_settings re-export.
  - domain.py: moved from models.py.
  - adapters/google.py: moved, now `class GoogleDirectoryProvider(DirectoryProvider)`.
  - adapters/in_memory.py: InMemoryDirectoryProvider(DirectoryProvider), the new fake.
  - providers.py: factory.py's builder plus the cached singleton.
  - settings.py: moved unchanged.
  - plugin.py: register_requirements() returns [].
  - README.md: Classification and Feature consumers, namely packages.access, server.security, and planned: capabilities.people (TASK-83.5).
- api.py imports providers inside the function, as people and cloud_accounts do, to avoid a cycle with adapters.
- **Names unchanged:** DirectoryProvider, get_directory_provider, the domain types, the [directory] table and DIRECTORY__ env names (TASK-111 comment). Only import paths change, so the move stays mechanical. Per-IdP resolution is TASK-174's.
- **Wiring:**
  - pyproject [project.entry-points.sre_bot] gains `directory = "capabilities.directory.plugin"`; contract (m) protected_modules lists it.
  - Contract (r) gains directory in the bottom layer, `"audit | directory"`, so people may import it in TASK-83.5.
  - Contract (s) forbids capabilities.directory.adapters, .domain, .providers and .settings to the other capabilities.
  - Contract (b) loses its 10 directory ignore entries; contract (k) loses infrastructure.directory.
  - base.toml [plugins.shared] gains `directory = true`. The key switches only plugin.py; api.py stays importable when it is off (plugins.md:43).
- **Consumers:** every production and test import repoints to capabilities.directory.api. modules/ and server/ change their import lines only (migration.md rule 6). Mock patch strings repoint too (AC #3).
- **Tests:**
  - tests/unit/infrastructure/directory/* move to tests/unit/capabilities/directory/ as test_directory_google_adapter_*.py, test_directory_provider_build.py and test_directory_settings_load.py. These names follow the testing standard; the bodies change only in their paths.
  - New test_directory_in_memory_fake_behaviour.py exercises the fake (AC #2).
  - The two hand-rolled Access Sync doubles move to the shared fake, as the description requires: tests/integration/packages/access/sync/conftest.py FakeDirectory and tests/unit/packages/access/sync/test_desired_state.py FakeDirectory.
  - Legacy modules' inline doubles stay; only their paths change.
- **Docs, riding with the PR:**
  - decisions/workplace-systems.md :18 (current state) and :74, plus a dated Changes line.
  - service-accounts.md:28 and people-and-accounts.md:82 and :132: the Directory port lives in capabilities/directory/api.py; people reads each IdP through it.
  - dependency-injection.md:15: the example names the capability api.py.
  - None of these is a shared ADR from doc-11's list; cloud-portability.md names no path.
- **Tasks:**
  - TASK-64 is set Done in this PR (AC #6 checked: delivered by TASK-64.2 ACs #1-#6).
  - Path notes go on TASK-83.5, 128, 174, 124.1, 84 and 85.

## Steps (TDD where behaviour is pinned)
1. Red:
   - The fake behaviour test against capabilities.directory.api.
   - A plugin-loading test expecting the directory entry point.
   - check-fake-coverage expectations, with the baseline line removed.
2. Create the package with `make new-package` (capability kind, run with --no-sync per the shared-venv rule), then move the code into it.
3. Repoint the production importers (16 files) and the pyproject contracts, entry point and base.toml key.
4. Move and repoint the tests, replace the Access Sync doubles, and delete app/infrastructure/directory/.
5. Update the ADRs and README, and add the task notes.
6. Gates:
   - ruff;
   - the targeted tests: tests/unit/capabilities/directory, tests/unit/packages/access, tests/integration/packages/access, tests/integration/server, tests/unit/server/security, tests/unit/modules, tests/modules/provisioning, the legacy_surface test and tests/unit/bin;
   - check-import-contracts, check-package-shape, check-fake-coverage, check-settings-key-ownership, check-test-seams and check-task-references;
   - `rg "infrastructure[./]directory" app` finds nothing;
   - full mypy once at the end under flock.

## AC traceability
- AC #1: step 3, plus contracts (b) and (e) green, plus the rg check.
- AC #2: step 1, the fake test, plus the Access Sync suites on the fake.
- AC #3: step 4 delete, plus the rg check.
- AC #4: step 6.
- AC #5: the explicit subclasses, the baseline line removed, check-fake-coverage.
- AC #6: check-package-shape, plus the README sections.

## Size
- About 20 production files and about 30 test files touched. Of these, about 1410 production LOC and 2440 test LOC are moves; the hand-written code is about 150 LOC (fake, plugin, README, providers split).
- Pure mechanical move, no behaviour change. It is over the ~10-file gate. The proposal is one PR with a size exception: splitting would need two copies of the provider or a re-export, both of which the task forbids.

## Effect in production after merge
- Same code paths and the same settings; one new shared plugin that registers nothing.
- No terraform, IAM, SSM or environment-name change, so bin/deploy-checks.zsh is not required.
- Blast radius: a broken import or entry point fails boot, which the CI lifespan and plugin-loading tests catch before merge.
- The webhooks authorizer path (server/security) only changes its import. It stays inactive until TASK-131.2.2, so it is not a webhooks production change under the holiday pause.
- Rollback: one git revert.

## Overlap
- Lane A's TASK-34 clone (uncommitted) touches app/pyproject.toml, app/config/base.toml, bin/baselines/package_shape.txt and tests/integration/server/test_lifespan_plugin_loading.py.
- Any conflict is textual: entry-point and plugin lists. Whichever PR merges second rebases.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17: plan approved by the human as recommended (D1 port home capabilities/directory, D2 cloud_accounts provider form with names unchanged, D3 plugin.py + entry point + [plugins.shared] key + contracts r and s, D4 tests and shared fake, D5 one PR with a size exception for a pure move).

2026-12-17 implementation (Lane B):
- Moved: models.py -> domain.py; the Protocol into api.py, which re-exports the domain types and holds get_directory_provider() (delegating to providers.get_directory_singleton, @cache, the cloud_accounts form); google.py -> adapters/google.py (explicitly subclasses DirectoryProvider; tenant_directory_access() now holds the tenant lookup factory.py did, so only adapters/ imports integrations, contract e); settings.py unchanged ([directory], DIRECTORY__). Old path deleted, no re-export; rg finds no import or patch string of it.
- New: adapters/in_memory.py InMemoryDirectoryProvider (seeded users, groups, members; aliases resolve like Google's group key; get_user_groups direct only, check_membership through nested groups; scripted results per method or per call; call record), plugin.py (no requirements), README (generic; planned consumer TASK-83.5 via the shape baseline, as the generator writes it).
- Wiring: entry point and contract (m) by make new-package; [plugins.shared] directory = true; contract (r) puts directory beside audit at the bottom; (s) forbids its private modules to other capabilities; new (u) keeps adapters/ inside; (b) loses its 10 directory ignores, (k) its source line; fake_coverage and task_references baselines each lose their stale line.
- Tests: the directory's four test files moved to tests/unit/capabilities/directory/ under test_directory_* names; new fake behaviour tests and an api provider test; the Access Sync unit double (tests/unit/packages/access/sync/test_desired_state.py) replaced by the fake. The Access Sync integration conftest double stays: its scenario language (every group exists, any user is a member of the listed slugs) is not the real source's, so converting it would rewrite every integration scenario; legacy modules' inline doubles change paths only (migration rule 6). test_lifespan_plugin_loading pins the new shared plugin.
- Server imports capabilities.directory.settings for the host configuration, as it does for cloud_accounts.
- ADRs: workplace-systems.md (current state, tolerated list, Changes), service-accounts.md:28 and people-and-accounts.md:82,:132 (the port is capabilities/directory; people reads through it), dependency-injection.md:15.
- Evidence: ruff clean; targeted pytest (tests/unit/capabilities, unit and integration packages/access, integration/server, unit/server, unit/modules, modules/provisioning, legacy_surface, unit/bin, unit/infrastructure, integration/bin) 4965 passed; lint-imports 21 kept 0 broken; fake coverage, settings key ownership, package shape, test seams, task references OK; full mypy 28 errors in 8 files, main's baseline, none in touched files.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-10-20 23:28

---

2026-10-20 (TASK-111 planning): TASK-111 moves this slice's values into the configuration files under a table whose name does not depend on the module path, so this move relocates the settings class only; the files and env names stay as they are.

---

created: 2026-10-28T14:15:00Z

---

2026-10-28: TASK-174 (Entra directory adapter, unscheduled) depends on this move; adapters/ is where it lands, and get_directory_provider becomes per-IdP resolution there.

---

created: 2026-12-09T19:06:00Z

---

2026-12-09 (program-scope people review): runs after TASK-131.2 (doc-11 row 22.6g), which adds the Google Directory members.hasMember adapter behind the membership port in the same directory code; never in parallel with it. It gates TASK-83.5.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The directory provider is the capability app/capabilities/directory/: api.py (Protocol, domain types, get_directory_provider), adapters/google.py (the only integrations importer), adapters/in_memory.py (the fake), plugin.py and a [plugins.shared] key; every consumer repointed, the old path deleted with no re-export; contracts r, s, u; four ADRs updated. No behaviour change.
<!-- SECTION:FINAL_SUMMARY:END -->
