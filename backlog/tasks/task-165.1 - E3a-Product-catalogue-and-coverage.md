---
id: TASK-165.1
title: 'Product catalogue: on-call products held by the bot as Backstage entities'
status: To Do
assignee: []
created_date: '2026-11-03T18:58:00Z'
updated_date: '2026-12-23T15:49:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-145.6
references:
  - .claude/skills/domain-model-evolution/SKILL.md
parent_task_id: TASK-165
type: feature
ordinal: 462000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The bot holds a small product catalogue of its own, for on-call only for now: the few products that have an on-call schedule or a contact, written by hand as Backstage entity files (Component or System) in the private repository cds-snc/sre-bot-content and copied into the image at build from a commit pinned in this repository. The organisation's repositories are neither scanned nor copied. The format is Backstage's because the bot will call the Backstage catalogue API later. A product is a role an entity plays: a Component (one deployable service, such as the SRE bot) or a System (several components as one service, such as GC Notify). Consumers read it through one ProductCatalog contract. Delivered by TASK-165.1.1 to TASK-165.1.3; TASK-165.1.4 (coverage report) and TASK-165.1.5 (Backstage adapter, with repositories, owner lookup and teams) are deferred and do not hold this epic open.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The approved decisions are recorded: scope, product identity and catalogue format in decisions/product-catalog.md; engagement scope, unowned repositories and tracking-issue confidentiality in decisions/incident-coordination.md
- [ ] #2 decisions/product-catalog.md records what happens once Backstage is the source: names and owners come from it, on-call fields stay in the private repository, joined by the entity reference
- [ ] #3 Tests and documentation verify the catalogue contract and its default adapter.
- [ ] #4 The plan of TASK-165.1.1 retains the reviewed scenario matrix from the domain-model-evolution skill; the ADR records identity and scope invariants, with contractual fields only.
- [ ] #5 A ProductCatalog contract with a default adapter over the bot's own entity files provides the products (components and systems) with their owner reference, on-call schedule and contacts, with no external catalogue configured; owner references are not expanded into people
- [ ] #6 A test boots the incident feature with no external catalogue configured and lists products from the bot's own source
- [ ] #7 Each product's on-call schedule reference from the legacy Drive folders is in the catalogue: a person exports the folders' properties once, confirms which folders are products (a report-placement folder is not one), and the values enter as a reviewed content change; every other property key is listed for a human ruling and none is dropped silently; no import code is written
- [ ] #8 Declare reads the schedule and the Notify contact from the chosen product: the legacy schedule adapter (core/adapters/legacy_schedule.py) and [incident_response] notify_management_placement_id are deleted
- [ ] #9 A product lists its contacts besides its on-call (a point_of_contact schedule reference or a chat group); declare invites each into the incident's conversation, a point_of_contact rotation's current people only within its coverage hours (outside them the announcement names the rotation and when coverage resumes), never paging them, making them commander or counting them as on-call; the Notify management invite becomes one such contact
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-04 (human approved, coordinated-incidents reconciliation): the incident record keeps an optional product meaning one product's response (incident-management.md 2026-11-04). This task defines its identifier (a product-catalogue id) and builds the ProductCatalog port in features/incident/core with its catalogue adapter (Backstage); TASK-145.6 no longer builds one over Drive folders. A product is not a team: teams own products many-to-many. Legacy stored items carry teams (a Drive folder name list) as a legacy attribute; nothing maps it to a product or infers engagements from it (D33). Adding product to declare (TASK-145.7 ships without it) is part of this task's consumer work or a follow-up it names.

2026-11-06 (TASK-36.1.2 OQ5, human-approved): depends on TASK-145.6 (core, where ProductCatalog lives) instead of all of TASK-145, and gates TASK-145.13, so the legacy schedule source (on_call.py, folder metadata) is not deleted before the product list holds the references. Scenarios for the plan: one schedule; none (declare invites nobody and says so); unknown metadata keys; self-managed rotation or after the Opsgenie end of service 2027-04-05 (system-typed reference, TASK-146.3); coordinated incident engaging many products; one schedule shared by several products; a folder that is report placement only.

2026-12-08 (Lane B, TASK-37.6.1.1 plan v1, human-approved, Q4): a webhook instance's owner team is a non-person identifier string until the catalogue provides team identifiers; once this task or TASK-165.6 (doc-15 D33) does, webhook owners are re-keyed onto them.

2026-12-16 (human, TASK-221.2 plan v2 OQ1 (c)): product contacts. oncall.md (purpose paragraph) and incident-management.md (2026-12-16 Changes line) record that a point_of_contact rotation reaches an incident only as a contact this catalogue lists for the incident's product, invited within its coverage hours and never paged, generalising the Notify management invite (AC #8). AC #9 added. Coverage hours come from TASK-221.3's capability check. Scenarios for the plan: a large product with several specialist rotations; a contact outside coverage at declare; a contact shared by several products; the CanadaLogin product (its website ATC is listed only on the website product or asset, TASK-165.6, never on CanadaLogin, TASK-221 AC #4). May be split into a subtask at planning.

2026-12-16 (TASK-221.3 plan v2, human H137): product contacts read a point_of_contact rotation through capabilities.oncall.api only: schedule_purpose (TASK-221.3.1), then on_call_now (covered now: empty outside coverage hours) and coverage_resumes for the announcement's 'when coverage resumes' (TASK-221.3.2). No separate on-duty call.

Roadmap ruling (human, 2026-12-16): the catalogue is decided together with the Backstage work: the catalog-info.yml files across repositories need maintenance but are the starting point, and reading the catalogue from Backstage as an external source is preferred where an instance has Backstage, so the bot builds less of its own. The bot's own product list stays the standalone default (the bot runs without any workplace system). The catalogue is the join key for owners across incident, access and cloud operations (TASK-166, TASK-227 to TASK-230); its timing follows the Backstage work, not this queue.

2026-12-23 (human, decision session: K1-K8, K2c and D28-D32 approved). Replaces the roadmap ruling of 2026-12-16 on timing, and every earlier note here that puts this task before TASK-145.13.

- K1 product identity: a product is a Backstage Component or System. GC Notify is a System of several components; the SRE bot is a single Component, for now. A System is created only when it groups several components. Pick lists show systems plus components that belong to no system. The incident stores the full entity reference (kind, namespace, name), since a component and a system may share a name. A component that later joins a system keeps its reference; past incidents group under the system through spec.system. A component without its own on-call or contacts uses its system's. A product that ends is marked retired, never deleted, so stored incidents still resolve.
- K2 storage: private repository cds-snc/sre-bot-content, valid Backstage YAML, one entity per file, file name equal to metadata.name. Fields Backstage does not have are annotations under the bot's own prefix (values are text). A file in sre-bot names the content commit; the main build checks that commit out, validates it, then builds; pull-request builds use the examples and hold no credential.
- K2c credential: a read-only deploy key on that one repository, recorded in toolchain.md with an owner and a yearly rotation; a dedicated GitHub App if the organisation disables deploy keys.
- K3 location: app/capabilities/product_catalog/ (consumers outside incident: TASK-37.6.3, 227, 228, 229, 230.2).
- K4 owner groups: Backstage Group entities named by GitHub team slug; owners written group:cds-snc/<team>. An owner grants no access.
- K5 schedules and contacts: at most one on-call schedule and any number of contacts per product; entered by hand, no import code.
- K6: this task does not gate TASK-145.13 (human, 2026-11-09, TASK-145.7 OQ12).
- D28 engagement scope: accepted, recorded in incident-coordination.md.
- D29 repository ownership: the bot's catalogue is authoritative; a repository is known by slug and numeric id and belongs to one product; several components in one repository therefore share a system. catalog-info files are a starting draft; CODEOWNERS and custom properties are hints.
- D30: a repository with no team is an unowned target held by the coordinator; no person target until a real case exists.
- D31: a tracking issue for an incident with the security flag or an embargo never goes to a public repository; visibility is read live and an unreadable one counts as public.
- D32: the coverage report is a leased bot job over the organisation's repository list.
- When Backstage serves the catalogue, entities that repositories already describe are dropped from the bot's copy: Backstage accepts one source per entity.

2026-12-23, later the same day (human, scope ruling with TASK-165.1.1 plan v2): the catalogue is on-call only for now. Superseded in the note above: K1's hidden components, inherited on-call and retired marker; K4's Group files; D29 (repository ownership) and D32 (coverage report), which wait for Backstage; the last bullet on dropping copied entities, replaced by S2. Unchanged: K2, K2c, K3, K5, K6, D28, D30, D31.
- S1: every file has an on-call schedule or at least one contact.
- S2: once Backstage is the source, names and owners come from it and the on-call fields stay in the private repository, joined by the entity reference.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-05T00:43:00Z

---

2026-11-05 (human, TASK-145.6 re-plan): the bot runs standalone; the default catalogue source is the bot's own product list, Backstage an optional adapter. AC #2 (Backstage adapter) replaced by AC #6 and #7. decisions/incident-management.md and organisation-content.md amended.

---

created: 2026-11-05T00:43:00Z

---

Correction to the previous comment: the replacements are AC #5 and #6 (renumbered after the removal).

---

created: 2026-11-09T18:37:00Z

---

Stack L OQ assessment 2026-11-09 (OQ1, OQ2, OQ12), proposed scope: the one-off genie_schedule import replaces the incident schedule-source adapter (TASK-146.3 in 145.7 L9a) with the catalogue entry and deletes its tolerated line; the Notify management invite trigger moves from [incident_response] notify_management_placement_id to the product id. AC #7 ('a report-placement folder is not a product') holds.

---
<!-- COMMENTS:END -->
