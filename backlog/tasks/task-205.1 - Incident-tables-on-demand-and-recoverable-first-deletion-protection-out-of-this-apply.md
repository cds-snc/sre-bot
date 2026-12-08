---
id: TASK-205.1
title: >-
  Incident tables on-demand and recoverable first; deletion protection out of
  this apply
status: Done
assignee: []
created_date: '2026-12-08T20:41:00Z'
updated_date: '2026-12-08T21:11:00Z'
labels:
  - incident
  - terraform
dependencies: []
references:
  - decisions/deployment.md
parent_task_id: TASK-205
priority: high
type: chore
ordinal: 575000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L11c.1. #1945's Terraform Apply failed on the four incident tables: AWS refuses an UpdateTable that changes DeletionProtection with anything else, and the AWS provider sends deletion_protection_enabled in the same request as the billing mode and the ceilings. Production is unchanged (describe-table, 2026-12-08). This PR drops deletion_protection_enabled from incidents, sre_bot_incident_timeline, sre_bot_incident_status_updates and sre_bot_incident_bindings, so its apply moves them to on-demand under the ceilings (tables and indexes) with 35 days of point-in-time recovery; TASK-205.2 then turns deletion protection on alone. decisions/deployment.md gains the rule: on an existing table, deletion protection changes alone, in its own PR and apply.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 terraform/dynamodb.tf: the four incident tables carry no deletion_protection_enabled and keep PAY_PER_REQUEST, the table and index ceilings and 35-day point-in-time recovery; terraform fmt and validate pass
- [x] #2 test_incident_core_tables_capacity_declaration.py checks on-demand, ceilings, 35-day recovery and backup, not deletion protection
- [x] #3 decisions/deployment.md Protection states that an existing table's deletion protection changes alone in its own PR and apply, citing the AWS refusal and the provider behaviour; Checks and Changes updated
- [x] #4 ruff, the targeted test, the make checks, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
- [x] #5 After merge: the Terraform Apply run succeeds and describe-table shows the four tables and three indexes on-demand under the ceilings with point-in-time recovery enabled at 35 days (human)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (2026-12-08; fix (a) approved by the human the same day, after #1945's apply failed). Branch task-205.1-incident-tables-on-demand-first from main 628dbb37; single PR.
Grounding: terraform/dynamodb.tf at 628dbb37 sets deletion_protection_enabled = true on sre_bot_incident_status_updates, incidents_table, sre_bot_incident_timeline and sre_bot_incident_bindings (#1945). The AWS provider v6.75.0 (unpinned: terraform/ has no lock file) builds one UpdateTableInput in resourceTableUpdate (internal/service/dynamodb/table.go: BillingMode and ProvisionedThroughput, DeletionProtectionEnabled, OnDemandThroughput, the GSI on-demand updates when switching to PAY_PER_REQUEST) and calls point-in-time recovery separately afterwards. AWS answered ValidationException 'DeletionProtection modification must be the only operation in the request'; describe-table shows all four tables unchanged.
Steps:
1. Test first: app/tests/unit/features/incident/core/test_incident_core_tables_capacity_declaration.py: test_each_incident_table_is_protected_and_recoverable becomes test_each_incident_table_is_recoverable (35-day PITR only); module docstring drops protection. (AC #2)
2. terraform/dynamodb.tf: remove the four deletion_protection_enabled lines; terraform fmt and terraform validate (init -backend=false). (AC #1)
3. decisions/deployment.md: Protection: an existing table's deletion protection changes alone, in its own PR and apply (AWS refusal quoted; the provider sends it with the table's other changes; CreateTable accepts it with the rest); Checks line of the declaration test; Changes line (2026-12-08, TASK-205.1). (AC #3)
4. Gates: ruff, the targeted test, the make checks; then full mypy and full pytest under the shared lock. (AC #4)
5. Bookkeeping: TASK-205.1 stays In Progress on AC #5 (the apply and describe-table, human); TASK-205 stays In Progress until TASK-205.2's apply; doc-11 rows 18.L11c.1 and 18.L11c.2.
Risk the tests cannot reach: AWS may refuse the combined on-demand switch with the table and index ceilings in one request; the provider is written to send them together (its phase 2a), and a refused request is refused whole, so the tables stay as they are (as today). Plan comment before merge: four in-place updates (billing_mode, on_demand_throughput, global_secondary_index, point_in_time_recovery), no deletion_protection_enabled, no replacement.
Size: 3 production files (dynamodb.tf -4 lines, deployment.md about +3), 1 test file; one subsystem (terraform plus its ADR); one git revert restores the old config (a revert after a successful apply switches the tables back to provisioned, which AWS allows at any time).
Merge: alone, in working hours, after deploy-checks pre and the plan comment; never in the same deploy window as another merge. Every Terraform Apply fails until it merges (Lane B's TASK-206 included).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 implementation (branch task-205.1-incident-tables-on-demand-first on main 628dbb37).
- terraform/dynamodb.tf: deletion_protection_enabled removed from incidents, sre_bot_incident_timeline, sre_bot_incident_status_updates and sre_bot_incident_bindings (terraform fmt realigned their first lines); sre_bot_webhook_inbox keeps its protection. terraform fmt -check clean; terraform validate (init -backend=false): Success! The configuration is valid.
- Test: test_each_incident_table_is_protected_and_recoverable became test_each_incident_table_is_recoverable (35-day PITR); the declaration, bindings-table and devcontainer-script tests: 32 passed. A removed assertion has no red step.
- decisions/deployment.md: Protection (an existing table's deletion protection changes alone in its own PR and apply; the AWS refusal quoted; the provider's resourceTableUpdate cited), Tolerated (the four incident tables until TASK-205.2), Checks (the declaration test), Changes line.
- Gates: ruff All checks passed; make check-import-contracts (17 kept), check-package-shape, check-test-seams, check-task-references, check-fake-coverage, check-settings-key-ownership OK; mypy: Found 30 errors in 9 files (main's baseline, none in a touched file); pytest tests --ignore=tests/smoke: 9609 passed.
- AC #5 (human): after the merge, the Terraform Apply run and describe-table/describe-continuous-backups on the four tables. TASK-205.1 stays In Progress until then; TASK-205.2 follows once it has applied.

2026-12-08 after #1947 merged (5c722368): Terraform Apply succeeded (human). describe-table and describe-continuous-backups (account 283582579564, 21:09 UTC): incidents, sre_bot_incident_timeline, sre_bot_incident_status_updates and sre_bot_incident_bindings ACTIVE, PAY_PER_REQUEST, OnDemandThroughput 1000/1000, DeletionProtectionEnabled false, PITR ENABLED 35; by_channel, open and by_conversation ACTIVE with 1000/1000. deploy-checks post (tmp/deploy-checks/post-20261208T210905Z.txt): rollout, boot_errors, runtime_errors, slack_up, version PASS; non_json_lines WARN on 4 import-time lines (coordination.factory debug, starlette TestClient warning), no app change in this PR. AC #5 checked; Done.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-08T20:41:00Z

---

2026-12-08 (human): fix (a) approved: drop deletion protection from this apply, then TASK-205.2 turns it on alone; go ahead with 18.L11c.1.

---
<!-- COMMENTS:END -->
