---
id: TASK-165.1
title: >-
  Product catalogue: the bot's own product list as the default source, an
  optional Backstage adapter, and a coverage report
status: To Do
assignee: []
created_date: '2026-11-03T18:58:00Z'
updated_date: '2026-12-16T21:46:00Z'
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
The bot must run standalone: its product catalogue's default source is a product list the bot holds (provisioned content or managed records, per decisions/organisation-content.md; this epic decides which), as no workplace system is a dependency (human, 2026-11-05, TASK-145.6 re-plan). The incident feature needs a stable catalogue contract for products, owner-group identifiers and repositories; the record's product id is the bot's own. Backstage is the organisation's larger catalogue: an optional adapter that may delegate to it when an instance configures it, never required; the catalog-info.yml clean-up across repositories is not a precondition. The organisation also needs a coverage report to reveal repositories that are absent from the catalogue. First run the D28-D32 decision session and record its outcome in decisions/product-catalog.md; keep group-to-person resolution out of this epic until D33 is decided.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The D28–D32 decisions are recorded in decisions/product-catalog.md, covering product and repository ownership, unowned repositories, tracking-issue confidentiality, and coverage.
- [ ] #2 A repeatable organisation-wide coverage report identifies catalogue gaps by repository and owner group and provides a metric/reminder path for the resulting clean-up.
- [ ] #3 Tests and documentation verify the catalogue contract, adapter behavior, and coverage output; the epic is not closed before the report runs.
- [ ] #4 The approved task plan retains the reviewed scenario/cardinality matrix from the domain-model-evolution skill: multiple repositories per product, shared dependencies, missing owners and products without repositories. The ADR records ownership and relationship invariants, with contractual fields only; tests cover the catalogue behavior introduced here.
- [ ] #5 A ProductCatalog contract with a default adapter over the bot's own product list provides products, owner-group identifiers, repositories for a product, and owner lookup for a repository, with no external catalogue configured; an optional Backstage adapter serves the same contract; owner-group identifiers are not expanded into people
- [ ] #6 A test boots the incident feature with no external catalogue configured and lists products from the bot's own source
- [ ] #7 Before TASK-145.13 deletes modules/incident, a one-off import carries each product Drive folder's genie_schedule into the bot's product list as the product's ScheduleReference; the folder-to-product mapping is confirmed by a human (a report-placement folder is not a product), every other appProperties key is listed for a human ruling and none is dropped silently; the plan settles schedules per product (legacy 0..1) against the scenarios recorded in TASK-36.1.2 OQ5
- [ ] #8 The one-off genie_schedule import replaces the incident schedule-source adapter (TASK-146.3, delivered in TASK-145.7) with the catalogue entry and deletes its tolerated line; the Notify management invite trigger moves from [incident_response] notify_management_placement_id to the product id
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
