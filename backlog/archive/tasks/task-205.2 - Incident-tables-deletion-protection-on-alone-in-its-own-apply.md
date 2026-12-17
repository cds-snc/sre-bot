---
id: TASK-205.2
title: 'Incident tables: deletion protection on, alone in its own apply'
status: Done
assignee: []
created_date: '2026-12-08T20:41:00Z'
updated_date: '2026-12-09T01:02:00Z'
labels:
  - incident
  - terraform
dependencies:
  - TASK-205.1
references:
  - decisions/deployment.md
parent_task_id: TASK-205
priority: high
type: chore
ordinal: 576000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L11c.2. After TASK-205.1's apply has succeeded: deletion_protection_enabled = true on incidents, sre_bot_incident_timeline, sre_bot_incident_status_updates and sre_bot_incident_bindings, and nothing else, so the provider's UpdateTable carries only DeletionProtectionEnabled (decisions/deployment.md Protection). The declaration test checks protection again. Closes TASK-205 with its AC #3 (deploy-checks and describe-table).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 deletion_protection_enabled = true on the four incident tables is the only change to them; the plan comment shows each table changing that attribute alone, in place
- [x] #2 test_incident_core_tables_capacity_declaration.py checks deletion protection on the four tables
- [x] #3 ruff, the targeted test, the make checks, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
- [x] #4 After merge: the Terraform Apply run succeeds and describe-table shows DeletionProtectionEnabled true on the four tables (human)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (2026-12-08; part of fix (a), approved by the human the same day; TASK-205.1 applied with #1947, 5c722368). Branch task-205.2-incident-tables-deletion-protection from main 5c722368; single PR; closes TASK-205.
Grounding: production after #1947 (describe-table 21:09 UTC): the four incident tables ACTIVE, PAY_PER_REQUEST, 1000/1000 on tables and indexes, PITR ENABLED 35, DeletionProtectionEnabled false. terraform/dynamodb.tf at 5c722368 matches that. The provider's resourceTableUpdate (v6.75.0) adds DeletionProtectionEnabled to the UpdateTableInput, and adds billing mode, on-demand throughput or GSI updates only when those attributes have changes; with none, the request carries DeletionProtectionEnabled alone (decisions/deployment.md Protection).
Steps:
1. Test first (red): app/tests/unit/features/incident/core/test_incident_core_tables_capacity_declaration.py: test_each_incident_table_is_recoverable becomes test_each_incident_table_is_protected_and_recoverable again (deletion_protection_enabled = true and 35-day PITR); module docstring names protection. Red on 5c722368 (4 failed), green after step 2. (AC #2)
2. terraform/dynamodb.tf: deletion_protection_enabled = true on sre_bot_incident_status_updates, incidents_table, sre_bot_incident_timeline and sre_bot_incident_bindings; terraform fmt realigns their first lines; nothing else changes; terraform fmt -check and validate. (AC #1)
3. decisions/deployment.md: Tolerated drops 'the four incident tables have no deletion protection until TASK-205.2 turns it on alone'; Checks line of the declaration test says protected again; Changes line (2026-12-08, TASK-205.2). (enabling AC #1; ADR kept current)
4. Gates: ruff, the targeted tests (declaration, bindings table, devcontainer script), the make checks; full mypy and full pytest under the shared lock. (AC #3)
5. Bookkeeping in the commit: TASK-205.1 Done (AC #5 with the describe-table and deploy-checks post evidence of 2026-12-08); TASK-205.2 In Progress on AC #4; TASK-205 note. After the apply (human): TASK-205.2 AC #4, then TASK-205 AC #3 (deploy-checks pre and post recorded; plans in place only) and TASK-205 Done, in the next PR's commit or a bookkeeping edit with the next Lane A PR. doc-11 rows 18.L11c.2 and 18.L11c.
Plan-comment gate before merge: the four tables each change only deletion_protection_enabled false -> true; no billing_mode, on_demand_throughput, global_secondary_index or point_in_time_recovery change (any of them would ride in the same UpdateTable and be refused again: then do not merge); no replacement. aws_iam_policy.sre-bot_secrets_manager may show again: its policy document is read during apply whenever a table it names has pending changes, and its ARNs do not change.
AC #1 wording proposed: 'deletion_protection_enabled = true on the four incident tables is the only change to them; the plan comment shows each table changing that attribute alone, in place' (the secrets policy re-render is not a table change).
Risk the tests cannot reach: an unexpected attribute drift in the plan (the gate above). A refused request changes nothing.
Size: 3 production files (dynamodb.tf +4 lines and realignment, deployment.md about 3 lines), 1 test file, 3 task files.
Merge: alone, in working hours, after deploy-checks pre; not in the same deploy window as 18.L12's rerun or any other merge. Rollback: one git revert turns protection off (an in-place update, again alone).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 implementation (branch task-205.2-incident-tables-deletion-protection on main 5c722368).
- Test first: test_each_incident_table_is_recoverable became test_each_incident_table_is_protected_and_recoverable; red on 5c722368 (4 failed, one per table), green after the terraform change.
- terraform/dynamodb.tf: deletion_protection_enabled = true after billing_mode on the four incident tables, terraform fmt realigned their first lines; the file is now identical to 628dbb37's (#1945) and no other table changes. terraform fmt -check clean; terraform validate: Success! The configuration is valid.
- decisions/deployment.md: Tolerated loses the four-tables clause; Checks line says protected; Changes line.
- Gates: ruff All checks passed; targeted declaration, bindings-table and devcontainer-script tests 32 passed; make check-import-contracts (17 kept), check-package-shape, check-test-seams, check-task-references, check-fake-coverage, check-settings-key-ownership OK; mypy: Found 30 errors in 9 files (baseline, none in a touched file); pytest tests --ignore=tests/smoke: 9609 passed.
- AC #1 verified on #1949 at abae2e3e: the terraform plan comment (0 to add, 5 to change, 0 to destroy) shows incidents_table, sre_bot_incident_bindings, sre_bot_incident_status_updates and sre_bot_incident_timeline each changing only deletion_protection_enabled false -> true in place (billing, ceilings, indexes and point-in-time recovery unchanged and hidden); the fifth change is aws_iam_policy.sre-bot_secrets_manager re-rendered from its policy document read during apply (same ARNs). The human still reads the plan comment of the head being merged before the merge. AC #4 (apply, describe-table) keeps the task In Progress; then TASK-205 AC #3 and Done.
- Lane B: TASK-206 merges after this apply and rebases onto it (doc-11 hand-off note).

- 2026-12-08 rebased onto main bd8d4137 (Lane B's #1946) without conflict; dynamodb.tf still equals #1945's declaration. Gates on the rebase (own venv: #1946 adds the audit entry point): ruff All checks passed; targeted tests 32 passed; the make checks OK; mypy Found 30 errors in 9 files (baseline); pytest 9587 passed. Conflicts with Lane B's #1948 (TASK-206) in decisions/deployment.md (Tolerated line, the Checks lines, the Changes end): both sides kept by whichever rebases second (TASK-206 merges after this apply).

2026-12-09: #1949 merged 2026-12-08 22:53 UTC (0cc6bfb3); its Terraform Apply run succeeded (human). deploy-checks post 2026-12-09T00:56:30Z (tmp/deploy-checks/post-20261209T005630Z.txt): rollout, boot_errors, runtime_errors, slack_up and version PASS (6f3a1436, the deploy after it); non_json_lines WARN (4 plain import-time lines, as before). describe-table and describe-continuous-backups 2026-12-09T01:00:49Z (account 283582579564, local endpoint unset): incidents, sre_bot_incident_timeline, sre_bot_incident_status_updates and sre_bot_incident_bindings each DeletionProtectionEnabled True, PAY_PER_REQUEST, on-demand ceilings 1000/1000, PITR ENABLED 35 days. AC #4 checked.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-08T21:16:00Z

---

2026-12-08 (human): plan approved with AC #1 reworded (the secrets policy re-render is not a table change); go ahead. Lane B's TASK-206 waits on this apply; its dynamodb.tf hunks are in the webhook tables only.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Deletion protection on for the four incident tables, alone in its own apply (#1949); describe-table confirms protection, on-demand 1000/1000 and 35-day PITR on all four.
<!-- SECTION:FINAL_SUMMARY:END -->
