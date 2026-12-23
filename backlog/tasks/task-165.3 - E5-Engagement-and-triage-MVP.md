---
id: TASK-165.3
title: E5 Engagement and triage MVP
status: To Do
assignee: []
created_date: '2026-11-03T18:58:00Z'
updated_date: '2026-12-23T15:58:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.1.1
  - TASK-165.1.2
  - TASK-165.2
references:
  - decisions/incident-coordination.md
  - large-scale-incident-analysis.md
parent_task_id: TASK-165
type: feature
ordinal: 464000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Deliver the first coordinated-incident workflow before workstreams or playbooks exist. A coordinator needs to engage products, collect explicit triage, and see an organisation-wide roll-up through Slack and the HTTP API. The flow must remain usable without GoAlert or standardized team groups: use the on-call port when configured and allow manual lead assignment otherwise.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A coordinator can engage, triage, reassign and disengage products through Slack and the HTTP API, with replay-safe behavior and stable identifiers.
- [ ] #2 Lead lookup uses only the on-call capability port when configured; without a source, the coordinator can assign a lead and the engagement records that it is unassigned until then.
- [ ] #3 The coordinating incident has a debounced Slack roll-up and receives durable engagement events through the outbox; integrations receive only neutral engagement intents.
- [ ] #4 Triage cards and deadlines support acknowledge, affected, not-affected with justification, reassignment, and escalation/reminder behavior.
- [ ] #5 Embargo can be set and lifted; only the coordinating incident's commander or deputy lifts it, audited; every relevant read path returns 404 to non-members, holders of incident.read_restricted included; notifications disclose only permitted minimum detail; an embargoed incident's conversation is private.
- [ ] #6 A scripted staging dry run demonstrates a CVE workflow end to end through Slack and the API; a full tabletop is optional.
- [ ] #7 The engagement and triage HTTP routes pass the TASK-163 edge test with no terraform change, and request bodies stay under the WAF Common Rule Set 8 KB body limit or a recorded scope-down decision covers them
- [ ] #8 The engagement record and the embargo state are created here through the domain-model evolution gate, through typed contracts and fakes (moved from TASK-165.2, 2026-12-14).
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-16 (TASK-146.1 rulings, human): lead assignment from on-call (doc-15:23, :42) consumes capabilities.oncall.api on_call_now, which returns OperationResult; an error result or no source falls back to manual assignment.

2026-12-11 (TASK-215, SEC.2d plan v2, human): the WAF's 8 KB body rule no longer blocks on /api/v1/ (it only labels there; the app's 512 KiB cap is the body limit, security.md Edge limits). This task's API bodies need no scope-down decision; the per-address edge limit on /api/v1/ is waf_api_rate_limit_per_address (default 6,000 per 5 min), to be reset from measured Backstage volume.

2026-12-18 (TASK-165.2.7 plan v2, human): for this task's planning: (1) a member=me filter on GET /api/v1/incidents (large-scale-incident-analysis.md :1628), left out of TASK-165.2.7; (2) a privileged incident.member.manage permission for the security tier, once a chat caller can hold a declared permission (after TASK-83.8); (3) name TASK-34's first consumer, Slack-first (TASK-165.2.5 is deferred and incident members need no queue); (4) a /members sub-resource with its first HTTP writer.

2026-12-23 (human, TASK-165.1 decision session): an engagement names a product, which is a Backstage Component or System, stored as its full entity reference. This task waits on TASK-165.1.1 and TASK-165.1.2 only.

2026-12-23 (human, scope ruling): the catalogue holds on-call products only, so an engagement may name a product that has no file; this task's plan settles how. A file is not a precondition.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-07T18:38:00Z

---

2026-12-07 (TASK-145.12.3 plan v2, human-approved): an embargoed incident's row in the incident list sheet (its title, or whether it has a row) is decided in the daily rebuild's row selection (core/list_rebuild.py) and in the live projection's row building (core/adapters/list_rows.py list_row); plan both with the embargo.

---
<!-- COMMENTS:END -->
