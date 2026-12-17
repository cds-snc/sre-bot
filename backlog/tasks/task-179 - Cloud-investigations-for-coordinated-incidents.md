---
id: TASK-179
title: Cloud investigations for coordinated incidents
status: To Do
assignee: []
created_date: '2026-11-03T18:59:00Z'
updated_date: '2026-12-17T17:35:00Z'
labels:
  - incident
  - investigations
milestone: m-7
dependencies:
  - TASK-145
references:
  - large-scale-incident-analysis.md
  - decisions/security.md
  - backlog/docs/doc-15 - Coordinated-incidents-delivery-map.md
type: feature
ordinal: 472000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Cloud investigations are a downstream, nice-to-have sibling to TASK-165. Start with a standalone investigation capability that can run outside an incident, then add incident engagement hooks only after the standalone boundary is proven. Keep agents read-only and use only confirmed, unclassified briefs; findings are reviewed inputs, never automatically published.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A new decisions/investigations.md records the security and data-classification boundary, supported provider choice, and human review requirements before implementation.
- [ ] #2 A standalone investigation can be initiated outside an incident and reports progress and findings through its typed capability contract.
- [ ] #3 The first provider is AWS DevOps Agent only where account coverage and security approval exist; future providers remain out of scope until their APIs and controls are assessed.
- [ ] #4 Agents cannot mutate cloud resources, and findings are never relayed or published as-is without human review.
- [ ] #5 An incident can optionally reference an investigation and relay permitted milestones across its bound surfaces without weakening embargo or membership checks.
- [ ] #6 decisions/investigations.md states how an incident's security flag and [incident_core] security_incident_ai apply to a cloud investigation started from an incident (the incident core guard covers content sent to a model; large-scale-incident-analysis.md rules unclassified information only)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Roadmap ruling (human, 2026-12-16): widen the investigation into a context bundle for the affected product: similar past incidents, recent changes (TASK-228) and open security findings (TASK-230.3), gathered into one view. The bot gathers; people decide. Any AI summary follows the [incident_core] security_incident_ai policy.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-17T17:35:00Z

---

2026-12-17 (TASK-34 plan v2, D16, human-approved): provider events arriving through EventBridge get their own SQS ingress queue (never the work queue), its payload parsed with Pydantic at the trust boundary, consumed by TASK-34.4's consumer host as one more queue binding. This task's scope gains that queue, its terraform and its binding.

---
<!-- COMMENTS:END -->
