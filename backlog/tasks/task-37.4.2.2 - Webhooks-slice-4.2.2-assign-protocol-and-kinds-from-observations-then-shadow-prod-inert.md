---
id: TASK-37.4.2.2
title: >-
  Webhooks slice 4.2.2: assign protocol and kinds from observations, then shadow
  (prod, inert)
status: To Do
assignee: []
created_date: '2026-12-01T15:42:00Z'
updated_date: '2026-12-15T21:41:00Z'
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
- [ ] #2 An instance seen with more than one protocol keeps `protocol` for its one member that carries no protocol-owned header (legacy_slack_json) and lists the others in `signalled_protocols`, each identified by its own header before the body is read (aws_sns by x-amz-sns-message-type; standard_webhooks and github by their headers), as a written, time-boxed exception: a request carrying a member's header goes to that member only, one carrying none goes to `protocol`, and nothing is chosen by body shape; an instance whose members would need two header-less protocols stays legacy and is listed for its owner (test)
- [ ] #3 The capability serves the webhook route through register_routes and a per-instance flag (legacy | shadow | pipeline, default legacy) selects the path (test)
- [ ] #4 In shadow the legacy path answers and posts as today, and the pipeline posts nothing and dispatches nothing (test)
- [ ] #5 webhook_shadow_result carries instance_ref, the kind matched by each path and structural digests of both renders, and never message text or payload values (test)
- [ ] #6 The passthrough-hardening fields and instances receiving more than one protocol are fingerprinted per instance (test)
- [ ] #7 The TASK-36.2 pins pass unchanged with every instance on legacy or shadow (test)
- [ ] #8 An internal ops note says how to move an instance to shadow and how to read the results (review)
- [ ] #9 The webhooks/sender-kinds content kind becomes required (required=True), so a deployment that mounts the route with no kinds fails boot naming the kind (moved from TASK-37.3 AC #1; boot semantics ship with this PR) (test)
- [ ] #10 In shadow, each delivery records, keyed by instance_ref, any reason the new route would refuse it (status and rule: media type, body cap, strict JSON, signature, topic); the media types and topics seen are read from TASK-37.4.2.1's observed_* attributes; never payload values, and never the URL token (test)
- [ ] #11 The ops note lists, per instance, the requests the new route would refuse and the topics learned, so a human can review them before cutover (review)
- [ ] #12 instances_table and inbox_table have drift tests against terraform/dynamodb.tf (key, indexes, ttl attribute, PITR period equal to the [webhooks] inbox_ttl_seconds default), per cloud-portability.md (test)
- [ ] #13 A test shows [server] max_body_bytes is at least every [webhooks] *_max_body_bytes (test)
- [ ] #14 The instance model keeps `protocol` unchanged and gains an optional `signalled_protocols` (expand only): written only by the upgrade job; WebhookAdmin shows it read-only, refuses it on create and PATCH, and refuses a PATCH of `protocol` while it is set; a record without it reads and writes as today and older code ignores it, so a revert leaves records readable; TASK-48's split removes it; an unknown member makes the record unreadable, never defaulted (test)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-01 (TASK-37.4.1.1, human-approved): rerun the shape step (dry run, apply) before the assignment, so records the legacy create wrote since have an instance_ref; this task says how long its own apply window lasts (incident-management.md rule 3).

2026-12-07 (TASK-37.6.1 plan v2, human-approved): the assignment step bumps the instance revision (every writer of an admin-visible attribute does, TASK-37.6.1.1), and an aws_sns assignment sets auth_tier enforce (auth_tier applies only to protocols that can arrive unsigned).
2026-12-07 hand-off from TASK-37.4.2.1 (plan v2 R5, human-approved): AC #10 narrowed to refusal reasons; media types and topics come from the observation attributes on each instance record: observed_<shape>_<media> (shape aws_sns, slack_json, text, access_request; media json, text, form, absent, other; value the first-seen ISO time) and observed_topic_arns (verified topics, capped) with observed_topic_revision. AC #1 reads the set of shapes: exactly one shape seen assigns a protocol, text assigns the upptime kind, aws_sns with another shape is flagged. The first-seen times allow a 'no new fact for N days' gate. Error answers and refusals are not observed. AC #12 (drift tests, row 22.3a hand-off) and AC #13 (body cap, row 22.3b hand-off) added: both guard the route mount (cloud-portability.md: before the route mounts).

2026-12-08 (TASK-37.6.1.1 plan v1, human-approved, Q3): WebhookAdmin may set protocol on a legacy record by PATCH; the assignment is guarded on an absent protocol, so it skips that record and reports it as already assigned.

2026-12-10 (INF-039, TASK-210 plan v2, human-approved): a learned topic becomes a topic_arns entry only after the human review checks its account against [webhooks] sns_sender_accounts; a topic from an unlisted account is never learned into an allowlist. TASK-37.4.2.1 recorded topics on 0 instances in production (2026-12-10 read), so the learning input is verified before this task relies on it.

2026-12-15 (human-approved, doc-11 open decisions, Lane B 2026-12-15 cutover safety, proposals v2): P1. AC #2 reworded and AC #14 added: the packet's Q8 rule (mixed instances stay legacy until split) conflicted with the cutover's no-caller-action rule and with unknown senders (7 instances received both SNS and Slack-shaped bodies on 2026-12-01). An upgraded instance may hold an ordered protocol set when each member identifies itself before the body is read (AWS: the x-amz-sns-message-type header suffices); header steering is safe because a claimed SNS message still verifies its signature and a body without the header gets the legacy tier it has today. The exception ends when TASK-48 splits the instance with its owner before its tier is enforced. Run domain-model-evolution on protocol -> protocols at planning. webhooks.md section 2 and the instance model are amended with this task's PR. Shadow results feed TASK-48.1's readiness report and TASK-37.4.4 captures refused deliveries after cutover.

2026-12-15 (#2017 Copilot review, fixed): AC #2 no longer names the legacy decode or media types as identifying signals: both read the body. The legacy path is one protocol (legacy_slack_json), so it is the header-less member that takes requests carrying no member's header. AC #14 no longer renames protocol to protocols: the shipped WebhookAdmin contract (TASK-37.6.1.1, TASK-37.6.1.2.2: singular protocol, PATCHable) stays, and the exception is an optional, read-only signalled_protocols, expand only; this task's PR changes http_admin.py's read model and its PATCH refusal.
<!-- SECTION:NOTES:END -->
