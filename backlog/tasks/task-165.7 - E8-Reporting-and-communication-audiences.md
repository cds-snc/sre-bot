---
id: TASK-165.7
title: E8 Reporting and communication audiences
status: To Do
assignee: []
created_date: '2026-11-03T18:59:00Z'
updated_date: '2026-12-16T21:46:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.3
  - TASK-147
references:
  - decisions/incident-coordination.md
  - large-scale-incident-analysis.md
parent_task_id: TASK-165
type: feature
ordinal: 468000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Coordinators need audience-specific updates, senior-management summaries, metrics, and one organisation-level postmortem that takes each workstream’s timeline and lessons as inputs. Audience membership is uncertain because standard Google Workspace product-team and role groups do not yet exist; resolve D33 at planning and use a reviewed explicit person list until a reliable source is accepted. Finding names the issues a report brings (E6b, TASK-165.10); postmortem contributions are called workstream inputs. E8 delivers reporting independently of findings. E6b follows this epic and owns integrating per-finding progress into these reporting surfaces, so that integration is not an implicit dependency or untracked follow-up here.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Coordination and senior-management audiences have distinct, authorized update paths and a reminder for the executive summary.
- [ ] #2 An umbrella incident can produce per-product external updates without disclosing information about other products.
- [ ] #3 Coordination metrics describe the agreed lifecycle and response measures without exposing embargoed content.
- [ ] #4 The organisation-level postmortem consumes each workstream's timeline and lessons as inputs through the postmortem capability after TASK-147.
- [ ] #5 D33 determines audience membership; until an accepted source is available, membership is configured as explicit people and never inferred from unstandardized groups.
- [ ] #6 Verification and drill incidents carry a marker on the record (shape decided at planning through the domain-model evolution gate, incident-management.md 2026-11-06) and are left out of metrics, reports and organisation-level views by default; the legacy upgrade's handling of legacy test incidents is decided at the same time
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-06 (human, TASK-180.1 reassessment): verification and drill incidents are marked and left out of metrics; accepted for now, revisited if it proves out of line with practice. Known legacy test incidents: 2 of 330 (TASK-145.6.2 D1). Until this ships, a verification incident's title starts with TEST and it is closed after the check.

2026-12-07 (TASK-145.12.6, human): the incident list sheet now projects start-of-impact, detection and end-of-impact times and TTR/TTD (columns F to J) from the record. Reporting audiences that need these metrics read them from the record or the incident API, never from the sheet (workplace-systems.md rule 5).

Roadmap ruling (human, 2026-12-16): add incident metrics computed from the records: time to acknowledge, time to resolve, on-call load per person and team, and overdue action items.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-07T18:38:00Z

---

2026-12-07 (TASK-145.12.3 plan v2, human-approved): the incident list sheet is rebuilt daily from the records (standing reconcile). AC #6 (verification and drill incidents left out of metrics): the list is 'the view people use for metrics' (workplace-systems.md :19), so drill/verification incidents leave it through the rebuild's row selection (core/list_rebuild.py, the one place that decides which incidents get a row); plan that filter with AC #6. No sheet code of its own.

---
<!-- COMMENTS:END -->
