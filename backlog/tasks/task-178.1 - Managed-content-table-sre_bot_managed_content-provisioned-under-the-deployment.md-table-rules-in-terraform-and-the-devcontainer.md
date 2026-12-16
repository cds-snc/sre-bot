---
id: TASK-178.1
title: >-
  Managed-content table: sre_bot_managed_content provisioned under the
  deployment.md table rules, in terraform and the devcontainer
status: Done
assignee: []
created_date: '2026-12-16T16:24:00Z'
updated_date: '2026-12-16T17:37:00Z'
labels:
  - content
milestone: m-7
dependencies: []
references:
  - decisions/managed-content.md
  - decisions/deployment.md
parent_task_id: TASK-178
priority: medium
ordinal: 622000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. The first managed kind (TASK-221.4: rotation overrides and declared time off) needs a version store, and managed-content.md has the first kind build it for every kind (TASK-178 split 2026-12-16, human, TASK-221.4 plan v1 D1). This slice provisions only the table, alone, because terraform applies on merge: one table for every managed kind, partition item_key (kind#scope#item), sort version_key (v#<zero-padded n>), so a write is a conditional create of the next version and the latest is a descending read (plan D3, no transaction). Expiry through expires_at (epoch seconds), set by kinds with a time-based expiry (plan D4). deployment.md Tables: on-demand under the two ceiling variables, deletion protection, 35 days of point-in-time recovery, in local.dynamodb_table_arns (task role and AWS Backup), and the same keys in .devcontainer/dynamodb-create.sh. No app code reads it yet. decisions/managed-content.md records the ruling: TASK-178.2 builds the write path now, the interim typed switch for the rotation kinds (D2), time-based expiry (D4) and the store shape (D3).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 terraform/dynamodb.tf declares sre_bot_managed_content (kinds kept by version count: 35-day point-in-time recovery, no TTL, backed up) and sre_bot_managed_content_expiring (kinds with a time-based expiry: TTL on expires_at, 7-day point-in-time recovery, in the backup exclusions with its reason): both item_key hash and version_key range keys (strings), PAY_PER_REQUEST under the two ceiling variables, deletion protection, ARN in local.dynamodb_table_arns
- [x] #2 .devcontainer/dynamodb-create.sh creates both tables with the same keys and the parity test passes
- [x] #3 A capacity, protection and retention declaration test covers both tables
- [x] #4 decisions/managed-content.md records the store shape, the version key encoding and its bound, time-based expiry and its table, the TASK-178 split and the interim deploy-time switch for the rotation kinds until OpenFeature
- [x] #5 Gates: ruff, targeted tests, terraform fmt
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-16 (human, TASK-221.4 plan v1 slice A0, D1-D4). 1. Test first: app/tests/unit/capabilities/managed_content/test_managed_content_table_declaration.py (on-demand under the ceilings, no fixed capacity, keys item_key/version_key, deletion protection, 35-day PITR, TTL expires_at, backed up). 2. terraform/dynamodb.tf: the resource after sre_bot_webhook_inbox, its ARN in local.dynamodb_table_arns. 3. .devcontainer/dynamodb-create.sh: the same keys, PAY_PER_REQUEST; the parity test passes. 4. decisions/managed-content.md: Migration and Changes lines (D1 split, D2 interim switch, D3 shape, D4 time-based expiry); deployment.md needs no edit (the rules hold). Production: an empty table, terraform apply on merge; deploy checks pre/post.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16: implemented in clone /home/vscode/clones/a0impl-162407 on main 52dad65b. Test first: tests/unit/capabilities/managed_content/test_managed_content_table_declaration.py (4 failed, then passed). terraform/dynamodb.tf: sre_bot_managed_content after the webhook inbox, ARN in local.dynamodb_table_arns (task role statement and backups; no index, so iam.tf needs no index ARN). Backed up and 35-day PITR: kinds keep versions longer than 35 days; declared time off's versions stay in recovery up to 35 days after their purge, within deployment.md's rule (window at most the table's retention). Devcontainer script: same keys, PAY_PER_REQUEST (no TTL locally, as deployment.md says). managed-content.md: time-based expiry, conditional-create versions, Migration (TASK-221.4 first kinds, TASK-178.1/.2/.3) and the tolerated deploy-time switch until TASK-178.3. Subtasks created: TASK-178.2, TASK-178.3 (gains the OpenFeature AC), TASK-221.4.1, TASK-221.4.2; TASK-221.4 deps restored (221.1, 221.3) after an edit replaced them. Gates: ruff (all), terraform fmt -check, targeted pytest 37 passed (table tests, parity) and 2037 (audit and incident core table tests), mypy on the new test, check_task_references, settings ownership, package shape, test seams OK, lint-imports 20 kept. No production Python changed: full mypy and pytest not run (config-only rule).

2026-12-16 Copilot review of #2024 (human ruling: a second table for expiring kinds): a table with 35-day point-in-time recovery and 30-day backups would keep expired time off restorable for weeks, against deployment.md (recovery at most the data's retention; a table whose items expire before the backup retention is excluded) and managed-content.md (an expired item cannot be restored). Kinds with a time-based expiry (declared time off, rotation overrides) move to sre_bot_managed_content_expiring (TTL, 7-day recovery, excluded from backups, as the webhook inbox); sre_bot_managed_content keeps the kinds kept by version count (35 days, backed up, no TTL). Also from the review: version_key is v# and six digits with a refused write past 999999; TASK-178.3 depends on TASK-178.2.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Provisioned the two managed-content tables, empty: sre_bot_managed_content for kinds kept by version count (35-day point-in-time recovery, backed up) and sre_bot_managed_content_expiring for kinds with a time-based expiry (TTL expires_at, 7-day recovery, no backups), both keyed item_key and version_key (v# and six digits), on-demand under the ceilings with deletion protection, with their devcontainer copies and a declaration test; managed-content.md records the TASK-178 split, conditional-create versions and their key bound, time-based expiry and its table, and the interim deploy-time switch for the rotation kinds. No reader.
<!-- SECTION:FINAL_SUMMARY:END -->
