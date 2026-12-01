---
id: TASK-37.4.1.1
title: >-
  Webhooks slice 4.1.1: run the instance upgrade job in production (dry run,
  then apply)
status: In Progress
assignee: []
created_date: '2026-12-01T15:42:00Z'
updated_date: '2026-12-01T17:59:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-37.4.1
priority: high
ordinal: 562000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Configuration PRs only, as TASK-145.7.8. After TASK-37.4.1 has deployed: one PR sets [webhooks] upgrade_mode = "dry_run" in production.toml; the human reads the report (blockers listed, counts); a second PR sets "apply"; the human records the applied report. The mode returns to off after a clean apply (incident-management.md rule 3). Reruns follow in TASK-37.4.2.2, TASK-37.6.1 and TASK-37.6.2, since the legacy create writes new records until it is deleted. Before the apply PR the job runs once on DynamoDB Local against a temporary table.

Production: prod data, inert for callers. Revert: a PR setting the mode to off. Change notice: none.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The dry-run and apply reports are recorded as counts in the notes, with zero blockers and nothing pending (human run)
- [ ] #2 Legacy webhooks still deliver and toggle after the apply (check)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-01), awaiting human approval; revised after a program-scope assessment of Q1 and Q2 (human ask). Pre-merge count: 0 (human, 2026-12-01). Covers PR 1 (dry run). PR 2 (apply) is planned from the dry-run report, as TASK-145.7.8 did. Base main 010f72e2 (#1922 merged and deployed). Branch task-37.4.1.1-upgrade-dry-run.

Facts checked
- production.toml sets [scheduler] enabled = true and has no [webhooks] table; the job ships off (base.toml). The TenantVerifier is a host core service, so the job resolves it in production. The task role has Scan on the webhooks table (terraform/iam.tf:39) and the table is on-demand, so the read cost is negligible.
- In dry_run every replica-leased interval (30 min, first run one interval after a task starts) does one consistent Scan and one Slack auth.test, writes nothing, and logs one webhook_instance_upgrade_report.
- A blocked run logs at error, so the error alarm (1 per minute, terraform/variables.tf) fires every interval until the mode is off. It cannot roll back a deploy: those alarms are CPU and memory only.
- The legacy create writes name, channel, active (bool) and hook_type, but its name check (webhooks_create.py:26) accepts a spaces-only name, which the job refuses; so a new record can block a run, and the pre-merge count does not see spaces-only values. The dry run reports one by creation time.

PR 1 (about 4 config lines, 1 test file, 1 README line)
1. TDD: test_webhooks_settings_environments.py: production resolves dry_run with interval 30, lease 900, cap 1000; ci and local stay off (real loader). Failing first.
2. app/config/production.toml: [webhooks] upgrade_mode = "dry_run", with a comment naming the README procedure.
3. capabilities/webhooks/README.md: the run ends with the mode off after a clean apply (Q1).
4. decisions/incident-management.md rule 3: a run ends with mode off once a report shows nothing pending; a task that needs a standing apply says until when (Q1 gap).

AC traceability: AC #1 steps 1-2 then the two reports; AC #2 is a human check after the apply.

Rollback: a PR setting the mode to off (or git revert), shipped by the deploy workflow. Blast radius: one Scan per 30 minutes plus one auth.test; nothing is written. Domain-model gate: not applicable, configuration only. Size gate: passes, one subsystem. Change notice: none.

Human steps
Before the merge (read-only; returns a count only, no ids). Anything other than 0 means a record the job will refuse, so the merge would alarm:
  env -u AWS_ENDPOINT_URL_DYNAMODB aws dynamodb scan --region ca-central-1 --table-name webhooks --select COUNT --filter-expression "NOT attribute_type(active, :b) OR NOT attribute_type(#n, :s) OR NOT attribute_type(channel, :s) OR #n = :e OR channel = :e OR (attribute_exists(hook_type) AND NOT attribute_type(hook_type, :s)) OR attribute_exists(instance_ref) OR attribute_exists(record_version)" --expression-attribute-names '{"#n":"name"}' --expression-attribute-values '{":b":{"S":"BOOL"},":s":{"S":"S"},":e":{"S":""}}' --query 'Count'
After the deploy plus about 30 minutes: read the report (README command). Expect mode dry_run, outcome succeeded, failures [], scanned about 123, already_upgraded 0, to_upgrade and pending equal to scanned, unreadable [], tenant_check success. Record counts only in the notes.

Assessment
Q1 mode after the apply: off, as TASK-145.7.8 (my v1 recommendation, keep apply on, is withdrawn).
- Prior: TASK-145.5.7.3 OQ18 (human, 2026-11-04) weighed leaving apply on to catch legacy writers and chose off after a clean apply, because one item with a blocker then fails every interval at error. TASK-145.7.8 did it.
- ADR: rules 3 and 6 describe discrete runs and a rerun after the last legacy writer. Gap: no rule says when a run's mode returns to off; OQ18 lives only in a task. Fix: step 4.
- v1's reason was wrong: the observe step (TASK-37.4.2.1) runs inside the route, which holds the record's own key, so it can write to a record that has no instance_ref.
- Upcoming, where the rerun is needed: TASK-37.4.2.2 (assignment; it decides its own apply window), TASK-37.6.1 (the API lists and reads by instance_ref, so a record without one is missing from it), TASK-37.6.2 (after the legacy create goes). Each gets a rerun line.
- Not done: stamping the shape in the legacy create. It is frozen code (migration.md rule 1), and rule 6 already covers legacy writers with a rerun.
- Practice: sources prefer new writes in both shapes before a backfill (Microsoft Azure SQL, Stripe); the ADR's rerun replaces that where the writer is frozen. Shopify calls such tasks ephemeral, used briefly and then deleted; GitLab requires a batched migration to be finalised. A reconcile loop suits standing state, and a migration has an end.
Q2 environments: settled. Rule 3 says per environment and TASK-145.7.8 changed only production.toml. local and ci stay off; a developer sets WEBHOOKS__UPGRADE_MODE in app/.env (configuration.md). Practice asks for production-like data on the same engine: the dry run reads production itself, and there is no staging environment. Gap in the tests: the runner was tested on InMemoryRecordStore only. Before the apply PR, run it once on DynamoDB Local against a temporary table (a step of PR 2, evidence in the notes).

Scope edits on approval
- This task: "the mode stays on apply, or returns to off" becomes "returns to off after a clean apply".
- TASK-37.4.2.1: the observation writes by the record's key and also works on a record without the shape. TASK-37.4.2.2, TASK-37.6.1, TASK-37.6.2: rerun lines as above.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Precedent: TASK-145.7.8 (dry_run PR, report read, apply PR).

2026-12-01: pre-merge count of records the job would refuse: 0 (human, read-only; spaces-only values not covered). Plan v2 approved (human).

2026-12-01 dry-run half implemented (TDD): production.toml [webhooks] upgrade_mode = dry_run; test_webhooks_settings_environments.py (failed first for production, then passed); README run procedure; incident-management.md rule 3. Verified: see the PR body. AC #1 stays open until the dry-run and apply reports are recorded; AC #2 after the apply.

2026-12-01 review (Copilot, #1925): a run is complete on an apply report with outcome succeeded, no failures and pending 0, since a failed read also reports pending 0; README and incident-management.md rule 3 reworded.
<!-- SECTION:NOTES:END -->
