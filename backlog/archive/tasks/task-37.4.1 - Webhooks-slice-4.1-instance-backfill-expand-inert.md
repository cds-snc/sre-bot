---
id: TASK-37.4.1
title: 'Webhooks slice 4.1: instance backfill (expand, inert)'
status: Done
assignee: []
created_date: '2026-11-25T20:48:00Z'
updated_date: '2026-12-01T16:12:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.3
references:
  - decisions/webhooks.md
  - decisions/migration.md
parent_task_id: TASK-37.4
priority: high
ordinal: 543000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The expand step of the cutover (decisions/migration.md; decisions/webhooks.md section 10). A single PR from main after Stack W. Re-scoped 2026-12-01 (human-approved, plan v2) after a program-scope assessment.

Scope: the in-app leased job of the legacy data upgrade rules (decisions/incident-management.md, Legacy data upgrade) writes each webhook record's shape: instance_ref (random, non-secret), auth_tier legacy, its destination as a workplace reference (triage from hook_type), and record_version 1. It never writes state, owner, protocol, sender kinds or topics. A record without a protocol reads as not provisioned and stays on the legacy path. The owner becomes optional on the instance model: none means unclaimed, and its contact is the destination channel.

Out of scope: learning the protocol from traffic (TASK-37.4.2.1) and assigning protocol and sender kinds (TASK-37.4.2.2); the production runs (TASK-37.4.1.1); any other write path (TASK-37.6.1).

Evidence: gate relaxed 2026-12-01 (human-approved); totals are in the notes. The repository is public: evidence here is totals only.

Size: ~200 production LOC, about 8 files.
Production: ships off in every environment, so it registers nothing. Legacy code ignores the new attributes.
Revert / blast radius: one revert; attributes already written stay and are harmless.
Change notice: none.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The legacy upgrade job (mode off, dry_run or apply) writes instance_ref, auth_tier legacy, one destination and record_version 1 onto every record below version 1, each in one guarded update; a rerun changes nothing (test)
- [x] #2 A record the job upgraded has no protocol, reads as not provisioned and so stays on the legacy path (test)
- [x] #3 state, owner, protocol, sender_kinds and topic_arns are never written, and the legacy active flag still decides whether an upgraded record is active (test)
- [x] #4 A record the job cannot read, a Slack tenant it cannot verify, a read past the cap or a failed read fails the run before its first write; dry_run reports the same and writes nothing (test)
- [x] #5 The job ships off in every environment and, with a mode set, registers as one leased interval job at startup; production changes its mode only through a configuration PR the deploy workflow ships (test + review)
- [x] #6 No log or report of the job holds a webhook id or a value derived from it, a channel or a user (test)
- [x] #7 An instance without an owner is readable and unclaimed; a malformed owner is still refused (test)
- [x] #8 The legacy route ignores the new attributes: the TASK-36.2 pins pass unchanged (test)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v1 (2026-12-01), awaiting human approval. Base origin/main 74c042a7. Nothing implemented.

## Finding that changes the task
decisions/incident-management.md (Legacy data upgrade) binds "every migration of stored legacy data, in this feature and others": one in-app leased job with a mode off | dry_run | apply, guarded updates, one report per run, "no one-off script". A workflow that writes the table would need a new OIDC role (terraform + CI + app = three subsystems) and a second runner. The job uses the task role, which already has Scan and UpdateItem on the table, and still changes production only through GitHub Actions: its mode is a checked-in production.toml key shipped by the deploy workflow. AC #4 is proposed to change accordingly (Q1).

## Design
1. Stored shape (store.py reader, unchanged). Per item: instance_ref (uuid4, random), owner {team, contact}, auth_tier "legacy", destinations [{system slack, tenant, conversation_id = channel, triage}], record_version 1 (marker). Evidence-keyed, separately: protocol and sender_kinds. topic_arns is not written here: none is known well enough to commit and this repository is public; it is learned in shadow (TASK-37.4.2) and set through TASK-37.6.1. Unset means no allowlist, as now.
2. `state` is never written: instance_from_item falls back to the legacy `active` flag, so the legacy toggle keeps working until TASK-37.6.2. A written state would silently disconnect it.
3. An instance with no protocol reads as not provisioned (instance_from_item returns None) and so stays on legacy. That is how a mixed instance is flagged (AC #3) and how the 50 quiet active and 18 inactive instances are kept safe: no protocol is guessed. `protocol_unset` in the report counts them, split mixed / no_evidence.
4. triage = hook_type "alert", and a missing hook_type is "alert", as the legacy route defaults (39 of 105 active instances have none). Nothing else of hook_type is carried: event types come from the kinds.
5. sender_kinds: aws_sns gets the ten kinds in legacy priority order with api-key-detected first (60; dynamodb-access and step-functions 55; cloudwatch-alarm 50; abuse-notification and blazer-check 45; budget-notification 40; auto-mitigation 35; iam-user 30; budget-auto-adjustment 25). Ties are written alphabetically and a test shows the tied pairs never both match. legacy_slack_json gets none, except the SimpleTextPayload instances, which list upptime (Q3).
6. Evidence input (Q2): [webhooks_backfill] lists of sha256(id) prefixes (12 hex) in production.toml: aws_sns (8), legacy_slack_json (23), legacy_slack_json_text (17), mixed (7). ids are random UUIDv4, so a digest does not reveal one. A digest matching no item, or listed twice, fails the run before its first write.
7. Two-phase per item, each a guarded update: shape guarded on record_version absent; evidence guarded on protocol absent (the ADR's side-store input rule). A lost guard is counted and retried next run. A rerun writes nothing. The Slack tenant comes from ConfiguredSystems and is confirmed by TenantVerifier before any write; an unreadable item (no channel or name) fails the run and is named by digest only.
8. No log, report or error carries the id: it is the URL credential. The report names items by digest and instance_ref.
9. Owner (Q4): team "unassigned" (an explicit marker, replaced by whoever answers in TASK-48), contact "slack:<tenant>:<channel>". The creator stays in the legacy user_id attribute.
10. The job stays registered until the last legacy writer (the legacy create, until TASK-37.6.2) is gone and a final run reports nothing pending; TASK-37.6.2 deletes it with its settings.

## Steps (single subsystem, ~300 production LOC, ~8 files)
1. Tests first (matrix below).
2. capabilities/webhooks/domain/instance_upgrade.py: pure plan per item (shape plan, evidence plan, unreadable reason), frozen dataclasses. ~110 LOC.
3. capabilities/webhooks/entrypoints/instance_backfill_job.py: runner over RecordStore.read_all and update, TenantVerifier, one structured report webhook_instance_backfill_report. ~120 LOC. (bin/package_layout.toml allows no new top-level module; a job sits in entrypoints/ like the sweeper.)
4. capabilities/webhooks/settings.py: WebhooksBackfillSettings ([webhooks_backfill]: mode, interval_minutes, lease_ttl_seconds, max_items, the four digest lists). ~40 LOC. base.toml: mode off; production.toml: digests, mode off.
5. capabilities/webhooks/plugin.py: register_background_jobs, registering nothing when off. The job module imports no providers.py (import-linter contract (p)).
6. README run procedure; decisions/webhooks.md section 10 and Changes line: the backfill is the in-app job, unset protocol means legacy. ADR edits from 2026-12-01 ride here.
7. Rollout, each its own PR after this one deploys: production.toml mode dry_run (read the report), then apply (recorded by counts only in the notes), under subtasks proposed at approval. This PR ships mode off, so it is inert.

## AC traceability
AC1 steps 2-5: test_webhooks_instance_upgrade_plans.py, test_webhooks_instance_backfill_applies.py (second apply writes nothing). AC2: plans file (order, upptime, default). AC3: plans file (mixed has no protocol, reads as not provisioned). AC4: settings and registration tests, plus review. AC5: legacy pins unchanged, plus one pin run over backfilled items, plus a legacy toggle of a backfilled item still disabling it in instance_from_item.
Existing test edited: test_webhooks_ingest_stays_dark.py (a job hook now exists: it must register nothing at mode off, and still no route or sweeper).

## Test matrix
Happy: each class; missing hook_type; inactive item. Boundary: cap exceeded; empty table; digest at prefix collision; item already current. Failure: read error; write error mid-run; tenant mismatch; unreadable item; unknown or duplicated digest: no write happens. Concurrency: guard lost between read and write; rerun after a partial run. Security: captured logs and report contain no id, channel or user. Settings: off by default, bad mode refused.

## Domain-model evolution
No entity is introduced or reshaped; WebhookInstance is as built in W3. Cardinality exercised: one instance has 0..1 protocol, 0..n kinds, 1 destination now (tuple allows many), 0..n topics. Contrasting scenarios: an SNS-only instance, and one that receives two protocols (stays unprovisioned; splitting is a later admin action).

## Assumptions to verify in implementation
read_all and update never log the key (check infrastructure/records/service.py update error path; test covers it). The by_instance_ref index is deployed (TASK-37.2.4, merged). The legacy readers ignore unknown attributes, and the Sentinel webhook_sent record gains the new attributes (no secret in them; note it). 12 hex digits collide for none of the 123 (checked).

## Blast radius and rollback
Inert: off by default, legacy ignores the attributes. Worst case on apply: wrong protocol on an instance, unused until TASK-37.4.2. Revert the PR, or set mode off; attributes stay and are harmless. Attributes are never deleted by a revert. Change notice: none.

## Hand-offs written on approval
TASK-37.4.2: unprovisioned instances must be observable in shadow (legacy path knows the matched type; record it by instance_ref) so the 7 mixed, 50 quiet and new instances get a protocol. TASK-37.6.2: delete the job, its settings and digests. TASK-37.6.1: setting protocol and topic_arns. TASK-37.5: AccessRequest model deleted, not ported.

## Known exception
The backfill writes instances before WebhookAdmin exists (managed-content.md one write path, TASK-37.6.1 AC #1). It is transitional, reported per run, guarded on absent attributes, and deleted by TASK-37.6.2; webhooks.md records it.

## Size
~300 production LOC, 8 files, one subsystem: under the gate. ADR and task edits ride along.

Plan v2 proposal (2026-12-01), awaiting human approval; supersedes v1 where they differ. Written after a program-scope assessment of Q1-Q5 (human ask). Nothing implemented; AC edits, ADR edits and other tasks' scope changes are applied on approval, because Q2 and Q4 change approved assumptions (domain-model-evolution section 4).

Read: doc-1, doc-2, doc-15, doc-17, doc-19 in full; doc-18 in part; doc-11 by whole-file search on the five topics plus its Lane B rows (truncated), not in full; configuration.md lines 35-60, organisation-content.md, managed-content.md, incident-management.md Migration and the webhooks and migration sections touched, not every ADR in full.

Q1 runner. Settled, no gap. incident-management.md Legacy data upgrade rule 3 names "this feature and others"; TASK-145.5.7 ("No bin script or management command: none can run in production"), TASK-145.7.8 and TASK-83.11 apply it. The conflict is in this task's AC #4, description and doc-11 row 22.5, from the TASK-168 packet. Fix: in-app leased job; reword them. The rule sits in an incident ADR, so migration.md and webhooks.md gain a pointer.

Q2 evidence source. Conflict: v1's digests in production.toml are withdrawn. security.md ("the URL webhook_id appears only in the route lookup") and webhooks.md 4; organisation-content.md makes an instance's protocol managed content, not deployment configuration. configuration.md (startup summary) says withheld values are never hashed, because a fast unsalted hash of a low-entropy value can be guessed; the ids are high-entropy, so the stated reason does not apply, but the rule's direction and the two records above do. OWASP's logging sheet allows a hashed session id only for tracking in logs. New design: learn the protocol from traffic. This task writes only the item's shape. TASK-37.4.2's route records, once per instance and only when new, what it sees (protocol, Content-Type, SNS topic, plain-text body) keyed by instance_ref, on the record. The job's second step assigns protocol and sender_kinds from that: SNS only -> aws_sns, Slack-shaped only -> legacy_slack_json, both -> left unset and flagged, nothing seen -> left unset. It also covers the 50 quiet and any new instance; the local inventory is only a cross-check (8 / 40 / 7). Rejected: digests or refs in configuration (managed data in deployment configuration, public), a new secret parameter, bulk API calls by a human.
Consequence: AC #2 and AC #3 move to TASK-37.4.2, which passes the size gate only if split (observe, then assign and shadow). A delay: an instance is assigned only after it sends.

Q3 upptime. No gap: migration.md step 2 parity by identifying facts; webhooks.md lets a legacy_slack_json instance list kinds; TASK-37.3 put the kind first. With Q2 it is assigned where a plain-text body was seen, so AC #2 reads "instances seen with a plain-text body list upptime".

Q4 owner. Gap and conflict: v1's "unassigned" breaks the Legacy data upgrade rule 7 (a value it cannot map with confidence is never guessed), and copying user_id into contact breaks people-and-accounts.md (new stored models refer to humans by person id). webhooks.md requires owner without a rule for an unknown one. Fix: owner becomes optional on the instance model; none means unclaimed; the contact for an unclaimed one is its destination, already stored as a workplace reference (rule 4). TASK-37.6.1 still requires an owner on create, and TASK-48 AC #1 still ends with an owner everywhere. Backstage requires an owner per component and its descriptor page says nothing about an unknown one. doc-15 D28-D32 treats unowned repositories as an explicit state, which agrees.

Q5 rollout. Settled: TASK-145.7.8 (one task, a dry_run config PR, then an apply config PR, reports read between) and doc-2 (runtime behaviour ships alone). One task, TASK-37.4.1.1, same shape.

Also found: TASK-37.4.2 plans a per-instance OpenFeature flag, but the app has no OpenFeature dependency and configuration.md adds the flagd provider only when a feature needs one. Its planning decides that cost, or an instance attribute instead.

Scope now (this task): shape step only, ~180 production LOC, 6 files. Steps 1-3 and 5-6 of v1 hold without the evidence step and digest lists; plus the reader change for an optional owner (store.py instance_from_item, kinds.py) and its tests. The written shape adds no owner attribute.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-26 (TASK-37.2.3, human-approved S1): a destination is a workplace reference, Destination(system, tenant, conversation_id, triage): the backfill writes system=slack and the configured [slack.tenant] id beside each channel id (workplace-systems.md rule 4).

2026-11-30 hand-off from TASK-37.3 (plan v2, human-approved): Upptime instances stay on legacy_slack_json and list the upptime kind, which that protocol now tries first (AC #2 unchanged). This task records the AccessRequest evidence (packet section 6, item 3) and decides whether that kind is ported or deleted.

2026-11-30 hand-off from TASK-37.3.1 (plan v2 R1-R5, human-approved): every SNS instance lists api-key-detected first (AC #2's ten SNS kinds); the engine tries sensitive kinds first anyway.

2026-12-01 evidence (human-collected CloudWatch export of webhook_invocation, window not verifiable from the export; totals only, public repository):
- 123 instances, 105 active. 55 active have matched traffic: 8 SNS only, 40 Slack-shaped JSON only, 7 both protocols. 50 active had no matched traffic (one of them only unmatched requests). No inactive instance had matched traffic.
- 3159 requests: 1539 WebhookPayload, 1167 AwsSnsPayload, 430 SimpleTextPayload, 23 unmatched (unknown, probe and inactive ids included). /api/v1/hook received 2 requests, both for ids that are not instances (TASK-37.4.3 AC #4).
- AccessRequest: none seen. The plan proposes deleting the kind rather than porting it.
- 13 instances saw more than one matched type; only the 7 that mix SNS with Slack-shaped JSON count as more than one protocol (AC #3). In several, curl sent the non-SNS requests, which may be manual tests; they stay legacy until split.
- Callers: SNS 1167 (equal to the SNS payload count), axios 700, Azure Logic Apps 417, curl 372, Python-urllib 367, other 136. User agents rarely identify a sender: 30 of the 55 show only generic clients.
- SNS topics: known for 2 of the 15 instances that received SNS; 3 subscriptions, all with no DLQ and the default delivery policy.
- Upptime: not identifiable. It posts {"text": ...}, which the legacy code classes as SimpleTextPayload; the user runs it only from GitHub Actions workflows; no user agent in the export matches the client its Slack option uses, and a quiet Upptime leaves no rows.
- Names are not unique (two pairs share name and channel), so evidence is keyed by a digest of the id.
Open for the plan: list the upptime kind on every instance with SimpleTextPayload traffic (proposed; changes AC #2); the protocol of the 50 active instances with no matched traffic (an infrequent SNS sender must not be assumed Slack-shaped); how the workflow reads per-instance evidence without storing ids; created_at for the name pairs. The per-instance inventory, without ids, URLs, addresses, accounts, users or channels, is kept outside the repository.

2026-12-01 implemented (plan v2, human-approved): domain/instance_upgrade.py (pure plan) and entrypoints/instance_upgrade_job.py (runner, one report per run), registered by plugin.py only when [webhooks] upgrade_mode is dry_run or apply; ships off. Owner optional on the model and reader. Unreadable records are named by creation time, not by a digest (security.md). Finding: a record without an active flag is inactive on the legacy route but active to the new reader, so the job refuses it. The tenant written is the one TenantVerifier confirms. Verified: full pytest 8955 passed; full mypy 32 errors in 10 files, all pre-existing in untouched files; ruff clean; ten make checks ok; the TASK-36.2 and TASK-36.1.4 pins pass with assertions unchanged, and test_webhook_upgraded_record_surface.py runs the legacy route and toggle over upgraded records. No human check is open here; the production runs are TASK-37.4.1.1.

2026-12-01 review (Copilot, #1922): created_at reaches the report only when it parses as a timestamp; a record_version that is not a whole number at or above 1 is unreadable; a record without a usable key is reported, not raised; docstring reworded. Tests added for each.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
In-app leased job that writes each legacy webhook record's shape (reference, tier, destination, version marker), off by default; the owner is optional on the instance model. pytest 8955 passed; production runs are TASK-37.4.1.1.
<!-- SECTION:FINAL_SUMMARY:END -->
