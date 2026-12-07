---
id: TASK-37.4.2.2
title: >-
  Webhooks slice 4.2.2: assign protocol and kinds from observations, then shadow
  (prod, inert)
status: To Do
assignee: []
created_date: '2026-12-01T15:42:00Z'
updated_date: '2026-12-07T16:37:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.2.1
references:
  - decisions/webhooks.md
parent_task_id: TASK-37.4.2
priority: high
ordinal: 564000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Takes TASK-37.4.2's shadow scope and, from TASK-37.4.1, the assignment (created 2026-12-01, human-approved). The upgrade job's second step, guarded on protocol absent, assigns protocol and sender kinds from TASK-37.4.2.1's observations; a human confirms the dry-run report against the local inventory's totals (8 SNS, 40 Slack-shaped, 7 both). The shadow run before cutover (TASK-168 research packet section 5, row 37.4s, and Q8). A single PR from main.

Scope: the capability serves POST /hook/{webhook_id} (and /api/v1/hook/{webhook_id} while that mount stands, see TASK-37.4.3) through register_routes, behind a per-instance three-state OpenFeature flag legacy | shadow | pipeline, evaluated with instance_ref in context, default legacy. In shadow the legacy path stays primary; the new pipeline verifies, decodes, matches, extracts and renders, persists nothing that dispatches and posts nothing, and emits webhook_shadow_result: instance_ref, the kind matched by each path, and a structural digest of both renders (block count, field names, text length and hash), never the text. The shadow also fingerprints the passthrough-hardening fields per instance (enforced in TASK-37.5) and finds instances that receive more than one protocol (they stay legacy until split).

Out of scope: moving any instance to pipeline (TASK-37.4.3).

Size: ~150 production LOC.
Production: prod, inert. Callers see no change.
Revert / blast radius: set the flag to legacy, no deploy; or one revert.
Change notice: none (inert); an internal ops note only (packet section 7.4).

Planning note: the app has no OpenFeature dependency and configuration.md adds the flagd provider only when a feature needs one; this task's planning decides that cost or an instance attribute instead. Re-apply the size gate at planning.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Instances seen with SNS only get aws_sns and the ten SNS kinds in today's priority order with api-key-detected first; Slack-shaped only get legacy_slack_json, with the upptime kind where a plain-text body was seen; nothing is guessed for an instance with no observation (test)
- [ ] #2 Instances seen with more than one protocol are flagged, get no protocol and stay legacy (test)
- [ ] #3 The capability serves the webhook route through register_routes and a per-instance flag (legacy | shadow | pipeline, default legacy) selects the path (test)
- [ ] #4 In shadow the legacy path answers and posts as today, and the pipeline posts nothing and dispatches nothing (test)
- [ ] #5 webhook_shadow_result carries instance_ref, the kind matched by each path and structural digests of both renders, and never message text or payload values (test)
- [ ] #6 The passthrough-hardening fields and instances receiving more than one protocol are fingerprinted per instance (test)
- [ ] #7 The TASK-36.2 pins pass unchanged with every instance on legacy or shadow (test)
- [ ] #8 An internal ops note says how to move an instance to shadow and how to read the results (review)
- [ ] #9 The webhooks/sender-kinds content kind becomes required (required=True), so a deployment that mounts the route with no kinds fails boot naming the kind (moved from TASK-37.3 AC #1; boot semantics ship with this PR) (test)
- [ ] #10 In shadow, each delivery records, keyed by instance_ref, its Content-Type and, for SNS, the topic, and any reason the new route would refuse it (status and rule: media type, body cap, strict JSON, signature, topic); never payload values, and never the URL token (test)
- [ ] #11 The ops note lists, per instance, the requests the new route would refuse and the topics learned, so a human can review them before cutover (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-01 (TASK-37.4.1.1, human-approved): rerun the shape step (dry run, apply) before the assignment, so records the legacy create wrote since have an instance_ref; this task says how long its own apply window lasts (incident-management.md rule 3).

2026-12-07 (TASK-37.6.1 plan v2, human-approved): the assignment step bumps the instance revision (every writer of an admin-visible attribute does, TASK-37.6.1.1), and an aws_sns assignment sets auth_tier enforce (auth_tier applies only to protocols that can arrive unsigned).
<!-- SECTION:NOTES:END -->
