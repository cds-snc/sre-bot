---
id: TASK-165.1.1
title: >-
  Product catalogue capability: on-call products read from Backstage entity
  files (dark)
status: Done
assignee: []
created_date: '2026-12-23T15:19:00Z'
updated_date: '2026-12-23T16:11:00Z'
labels:
  - incident
milestone: m-7
dependencies: []
parent_task_id: TASK-165.1
type: feature
ordinal: 665000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build app/capabilities/product_catalog/ with the ProductCatalog contract and its default adapter over provisioned Backstage entity files (Component and System). The catalogue holds only the few products that have an on-call schedule or a contact, written by hand. The content loader accepts one header today (kind as owner/kind, version, id); a content kind can now declare the Backstage envelope (apiVersion, kind, metadata.name) instead, and existing kinds do not change. Nothing consumes the catalogue yet.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 decisions/product-catalog.md records the scope (on-call only for now), product identity, the file format, S1 and S2; provisioned-content.md allows a kind to declare the Backstage envelope and names the private repository as the interim location; organisation-content.md, incident-management.md, incident-coordination.md and oncall.md are amended as plan v2 lists; DRAFT-2 is archived
- [x] #2 Component and System files load through the content loader and are checked against the bot's rules and, by the validator command, Backstage's published schemas; webhook sender kinds and the managed content export are unchanged
- [x] #3 A file with neither an on-call schedule nor a contact, a person as owner, a missing language, an unknown sre-bot/ field or an unknown schedule system is refused, naming the file and field and never the value
- [x] #4 ProductCatalog lists every product and returns one by its full entity reference, with its names, owner reference, on-call schedule and contacts; an unknown reference answers NOT_FOUND
- [x] #5 Example files cover a component, a system and a product with a contact only; an instance with no catalogue content still boots
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
# Plan v2, approved 2026-12-23 (human): S1, S2 and the task changes of section 8

Replaces v1 (plan-v1.md). Two reasons: the human's scope ruling below, and a full assessment of every decision, which v1 lacked for P7, P8, P11 and P12 and which used no source but Backstage.

One pull request, dark: nothing reads the catalogue yet. `git revert` restores everything, and production has no catalogue files yet.

## 1. Scope ruling (human, 2026-12-23)
- The catalogue exists for on-call only, for now: the few products that have an on-call schedule or a contact, written by hand in sre-bot-content.
- The organisation's repositories are not scanned for catalog-info files, and their entries are not copied.
- Files use Backstage's format because the bot will call the Backstage catalogue API later.

## 2. Assessment, decision by decision
Sources: a search of all 41 ADRs for each decision's subject and a reading of the sections found (not a full re-read of every ADR); doc-11, the only open backlog doc (doc-1 and doc-2 no longer exist); every open task and draft that names the catalogue, in both lanes; the online sources in section 9.

| Decision | ADR | Prior and upcoming tasks | Practice | v2 |
| --- | --- | --- | --- | --- |
| P1 file header per kind | provisioned-content.md Format allows one header: **amend** | TASK-37.1 built the loader; TASK-178.3 and 170 reuse it | the Backstage API returns the same envelope plus `relations`, `uid`, `etag` | keep; the model ignores fields it does not use, so the later adapter reuses it |
| P2 cross-file checks | provisioned-content.md Loading asks for them within the content | none | Backstage itself accepts references to entries it does not hold | **drop**: owner and system name entries that live in Backstage, so an absent one is normal |
| P3 folders | provisioned-content.md Format | webhooks precedent | none needed | keep; two kinds, `components` and `systems` |
| P4 prefix of our fields | organisation-content.md: no organisation literal in app code. **Gap**: a published format key | none | Backstage asks for a domain prefix on annotations an open-source plugin shares with others; it accepts any DNS label | **`sre-bot/`**, the project's name. The project owns no lasting domain (`sre-bot.cds-snc.ca` is not in use and the base URL may change: human, 2026-12-23), and S2 keeps these fields in the bot's own files, never in Backstage, so nothing can collide |
| P5 both languages | i18n.md:29, languages.md:32 | webhook titles (TASK-37.2.1) | none needed | keep, now on every file: they are few and written by hand |
| P6 on-call as `<system>:<id>` | workplace-systems.md rule 4; oncall.md:48 forbids naming Opsgenie outside the on-call capability: **v1 conflicted** | TASK-146.3 (ScheduleReference), TASK-221.3 (purpose asked at read time) | PagerDuty and incident.io link on-call through an annotation | keep the form; the known systems come from the on-call capability's api.py |
| P7 retired marker | **gap** | K1 (2026-12-23) said retired, never deleted | Backstage deletes an entry whose source is gone (`orphanStrategy: delete` is the default) | **drop**: consumers must cope with a missing entry anyway. TASK-165.1.3 stores the product's name with its reference |
| P8 repository and its id | product-scope.md:27 leaves ownership to the Backstage work | D29, D32; TASK-228, 230.2 want repositories | none needed | **drop**: Backstage's API answers it later |
| P9 async contract returning a result | outbound-clients.md:39, operation-result.md | OnCallLookup precedent | by-refs answers null for a missing entry | keep, reduced to two reads |
| P10 import order | plugin-architecture.md; import contract (r) | people was placed the same way | none needed | **simplify**: the catalogue joins the top layer, on-call moves one layer down |
| P11 Backstage's schemas in CI | toolchain.md: **gap** on vendored files | TASK-165.1.2 runs the validator | Backstage publishes them with each release | keep, five files; the proof that our files stay compatible |
| P12 item limit | provisioned-content.md | none | none needed | **drop**: 200 is plenty |
| P13 unknown owner | incident-coordination.md | D30, TASK-165.6 | Backstage requires `spec.owner` | not needed here: a listed product has a team |
| Group files (K4) | webhooks.md:155, an owner is a team | TASK-37.6.3 can use IdP groups instead; D33 | Backstage holds groups | **drop**: no reader yet. The owner stays a reference to a team, checked for form; a person is refused |
| Enablement key | plugins.md:47: **v1 conflicted** | audit, people precedents | none needed | `[plugins.incident_response]`, since incident is the only area reading it |

**A gap none of us had covered: where on-call data lives once Backstage is the source.** Many catalog-info files are in public repositories, and schedule and Slack ids are not public. incident.io solves the same case by syncing the catalogue from Backstage while the schedules linked to it stay in incident.io, never overwritten. Recommendation (S2): later, name and owner come from Backstage, and the on-call fields stay in sre-bot-content, joined by the entity reference. Each field then has one source, which keeps organisation-content.md:41 (an item has one source) once it says so per field. No code now: the reference as key is what makes it possible.

## 3. Two scope decisions
- **S1** Every file must have an on-call schedule or at least one contact; one with neither is refused. This holds the catalogue to its purpose.
- **S2** The later split above, recorded in product-catalog.md.

## 4. Model
`EntityRef(kind, namespace, name)`, written in full and lowercase, as Backstage asks for references passed between systems. `Product(ref, titles, owner, system, on_call, contacts)`.

Every file is a product people can choose. K1's rule that a system hides its components is not needed here: a component gets its own file only when it has its own on-call or contact. Nothing is inherited from a system; two files may name the same schedule.

| Scenario | Result |
| --- | --- |
| SRE bot, one component | one Component file |
| GC Notify, a system with one on-call | one System file; its components have none |
| CanadaLogin and its website | a System file with the product's on-call, a Component file with the website's contact; both can be chosen (closes v1's open point) |
| Component and system of the same name | allowed; the full reference tells them apart |
| One schedule shared by two products | allowed |
| Neither schedule nor contact | refused (S1) |
| Owner or system not held here | allowed; it lives in Backstage |
| Owner is a person | refused |
| Product removed later | the file is deleted; a stored reference answers NOT_FOUND and the incident keeps its own copy of the name |
| Misspelt field under our prefix, unknown schedule system | refused |
| Schedule id that does not exist | not checked at boot; declare invites nobody and says so, as today |

Example:

```yaml
apiVersion: backstage.io/v1alpha1
kind: Component
metadata:
  name: example-website
  annotations:
    sre-bot/title-en-US: Example website
    sre-bot/title-fr-FR: Site Web exemple
    sre-bot/on-call: opsgenie:<schedule id>
    sre-bot/contacts: |
      rotations:<handle>
      slack-group:<tenant>/<group id>
spec:
  type: website
  lifecycle: production
  owner: group:example-org/example-team
  system: example
```

## 5. Steps
1. `contracts/content/kinds.py`, `__init__.py`: `ContentHeader` with today's rules as the default, and `EntityHeader(api_versions, kind)`; `ContentKind.header`.
2. `infrastructure/content/loader.py`: `_validate` asks the kind's header. Native messages unchanged.
3. `capabilities/oncall/api.py`: exports the known schedule systems.
4. `capabilities/product_catalog/` from the generator, planned consumer TASK-165.1.3: `domain.py`, `schemas.py` (file models, two kinds), `api.py` (`ProductCatalog.list_products`, `get_product`; `build_product_catalog(services)`), `adapters/provisioned.py`, `adapters/in_memory.py`, `providers.py`, `plugin.py`, `README.md`.
5. `pyproject.toml` and `uv.lock`: entry point, protected module, layers, api-only contract, jsonschema-rs 0.65.0 (already locked) as a direct development dependency. `config/base.toml`: enablement key. `bin/baselines/package_shape.txt`: planned-consumer line.
6. `bin/backstage_schemas/`: five schema files from v1.58.0 with licence notice; `bin/check_content_schemas.py` applies them to kinds with the entity header.
7. `content/examples/product-catalog/`: a component, a system, a component with a contact only. Generated `content/schemas/product-catalog/*.json`. Examples README.
8. ADRs: new `product-catalog.md` (scope, identity, format, S1, S2) and its index line; `provisioned-content.md` (header, owner folder name, the private repository as interim location); `organisation-content.md` (products row: provisioned; one source per field for S2); `incident-management.md` (:32 the product is an entity reference; :114 products are a capability; :199 no longer gates TASK-145.13); `incident-coordination.md` (D28, D30, D31); `oncall.md` (the product's schedule comes from the catalogue). `product-scope.md:27` stays as written: v1 was wrong to correct it, since ownership does follow the Backstage work. DRAFT-2 archived.

Estimate: 350 to 400 hand-written production lines, half of v1. The size exception is still needed for the number of files.

## 6. Tests (app/tests/unit/)
| AC | Tests |
| --- | --- |
| files load, others unchanged | infrastructure/content/test_content_loader_entity_header.py; existing loader, webhook and managed export tests pass unedited |
| Backstage compatible | bin/test_bin_check_content_schemas_backstage.py; an entity as the Backstage API returns it (with relations, uid, etag) parses |
| refusals | capabilities/product_catalog/test_product_catalog_files_parse.py: every refused row of section 4, naming file and field, never the value |
| reads | test_product_catalog_products_list.py, test_product_catalog_product_get.py (both adapters), test_product_catalog_entity_ref_parse.py |
| no content | test_product_catalog_boot_without_content.py |
| ADRs | review |

Gates: ruff, targeted tests, the make checks for content schemas, import contracts, package shape, fake coverage, settings ownership, test seams and task references; full mypy once at the end; the full pytest runs in CI.

## 7. Blast radius
Every boot runs the changed loader; a regression would stop a deploy and the ECS circuit breaker keeps the previous revision. The webhook files are the only production content, and their tests stay unedited as proof. No secret, table, permission, announcement or change notice.

## 8. Scope changes to other tasks, once approved
- **TASK-165.1.1**: ACs reworded to this plan (no Group files, cross-file checks, repositories, retired marker or fallback).
- **TASK-165.1**: AC #2 (coverage report) leaves the epic; AC #4 and #5 lose repositories and owner lookup, which move to TASK-165.1.5. The K1 (hidden components, fallback, retired), K4 (Group files), D29 and D32 notes are marked superseded by the scope ruling.
- **TASK-165.1.2**: first content is the few on-call products, no comparison with repositories' own files.
- **TASK-165.1.3**: stores the product's name with its reference. Its plan settles how the product list and today's Drive folder list, which has every product, live side by side.
- **TASK-165.1.4** coverage report: deferred to after Backstage. The bot's GitHub App is no longer needed for the catalogue.
- **TASK-165.1.5** Backstage adapter: gains S2, repositories, owner lookup and groups. Reads by-refs and by-query with a token limited to the catalogue plugin; `GET /entities` is not used.
- **TASK-165.3**: an engagement may name a product that has no file. Its plan settles how; a file is not a precondition.
- **TASK-228** (deploys mapped to products), **TASK-230.2, 230.3, 230.5** (owners): wait on TASK-165.1.5 instead of TASK-165.1. **TASK-165.6** does not: nothing in Backstage blocks incident work (human, 2026-12-18), so responders name a repository by hand until the adapter can suggest it. **TASK-227, 229** work for listed products only until then.
- **TASK-37.6.3** (Lane B): cannot take team membership from this catalogue; the IdP group option stands. Note in doc-11 for Lane B.

## 9. Sources (read 2026-12-23)
- Annotations and prefixes: https://backstage.io/docs/features/software-catalog/extending-the-model
- References in full and lowercase: https://backstage.io/docs/features/software-catalog/references
- Removed entries: https://backstage.io/docs/features/software-catalog/life-of-an-entity
- Catalogue API v1.58.0: github.com/backstage/backstage, plugins/catalog-backend/src/schema/openapi.yaml; https://backstage.io/docs/features/software-catalog/api/get-entities-by-query/
- Token limits: https://backstage.io/docs/auth/service-to-service-auth
- On-call beside a Backstage catalogue: https://docs.incident.io/catalog/backstage
- On-call through an annotation: https://support.pagerduty.com/main/docs/backstage-integration-guide
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 (human, scope ruling): the catalogue is limited to on-call for now: only products with an on-call schedule or a contact, written by hand; the organisation's repositories are neither scanned nor copied; Backstage's format is used because its catalogue API is called later. Plan v2 approved the same day with S1 and S2. Prefix of the bot's own fields: sre-bot/ (sre-bot.cds-snc.ca is not a domain in use and the base URL may change). Single PR with a size exception (human).

2026-12-23 (human): implementation decisions I1-I7 approved: names from sre-bot/title-en-US and sre-bot/title-fr-FR (Backstage's title is accepted and not read); apiVersion v1alpha1 and v1beta1; names lowercase, at most 63 characters, equal to the file name; a chat group contact is a small type of the capability with system, tenant and id; an unknown reference is NOT_FOUND; a rotation that does not exist is not checked at boot; own branch from main.

Deviation from plan v2: Backstage's published schemas are checked by a separate command, bin/check_backstage_entities.py, run by the same make check-content-schemas. check_content_schemas must stay runnable inside the built image, which holds no JSON Schema library. Contract addition: capabilities.oncall.api exports SCHEDULE_SYSTEMS so the catalogue checks a schedule's system without naming the systems itself. Verified: 2509 unit tests (capabilities, bin, content loader) passed, integration suite passed, 21 import contracts kept, all structure checks pass, full mypy at main's baseline (28 errors in 8 files, none in this change). Full pytest runs in CI.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The product catalogue capability reads on-call products from Backstage Component and System files, checked against the bot's rules and Backstage's own schemas. The content loader accepts a second header, the Backstage envelope; existing kinds are unchanged. Dark: nothing reads the catalogue yet and this repository holds examples only. New ADR product-catalog.md; seven ADRs amended or indexed.
<!-- SECTION:FINAL_SUMMARY:END -->
