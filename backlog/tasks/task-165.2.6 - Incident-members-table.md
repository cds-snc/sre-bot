---
id: TASK-165.2.6
title: Incident members table
status: Done
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-18T16:33:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.2.1
parent_task_id: TASK-165.2
ordinal: 605000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Sixth slice of TASK-165.2, terraform only. An empty table, applied before the code that uses it.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The members table exists in production, empty, with its keys matching the declaration planned for TASK-165.2.7.
- [x] #2 The table is on-demand under the two ceilings, has deletion protection and 35 days of point-in-time recovery, is in the table list for the task role and the backups, and the declaration tests cover its keys and settings
- [x] #3 Every DynamoDB permission of the task role is in its own policy attached to the task role, the shared policy holds none, and the task role keeps every table and index it had
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-18 (human, M1-M7 as recommended). Assessed against every ADR, doc-11, large-scale-incident-analysis.md §6.7, the TASK-165.2 plan and the tasks of both lanes.

Decisions:
- M1 keys: table `sre_bot_incident_members`, `PK` = the incident id (the root's for a coordinated incident, since visibility resolves the root), `SK` = the person id (people-and-accounts.md:31), both strings like the other incident tables. A membership check is one GetItem; the roster is one Query. Source, added_by and added_at are attributes decided in TASK-165.2.7.
- M2 no index: added online by the first reader that lists by person (AWS: a GSI is added to a live table and backfilled while it stays available).
- M3 table settings: deployment.md "Tables" (on-demand under the two ceilings, deletion protection, 35 days of PITR, in local.dynamodb_table_arns for IAM and backups); covered by the incident tables' declaration test. No TTL: a member row holds only a person id and stays with its incident.
- M4 IAM split (comment #1): every DynamoDB statement moves to its own policy `sre-botDynamoDB` on the task role, as sre-botWorkQueue was split; the shared policy's update depends_on the new attachment so the task keeps table access mid-apply.
- M5 the task role gets the new table now (through the table list), so TASK-165.2.7 ships with no terraform.
- M6 TASK-165.2.7 keeps its outline until TASK-83.16 merges (TASK-165.2 plan); its two open questions are recorded on it.
- M7 the permission stays `incident.read_restricted` (ADR and code); the analysis's `view_restricted` is superseded.

Changes: terraform/dynamodb.tf (table, table list), terraform/iam.tf (policy split), .devcontainer/dynamodb-create.sh (local table), tests: the members table's keys, the task role's DynamoDB policy, the capacity declaration test's fifth table.

Rollout: the merge runs tf_apply and an unchanged-code deploy (a test under app/ changed). Rollback: deletion protection makes a plain revert's apply fail when it tries to delete the table, so the table is not reverted with the rest. The policy split is undone by reverting terraform/iam.tf alone; the empty table stays (on-demand, no stored items, no cost). Removing the table takes two PRs, both through tf_apply: one sets deletion_protection_enabled = false, the next deletes the resource and its table-list entry (and the local script and tests).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-18 implemented in clone members1652-152523 (branch task-165.2.6-incident-members-table from 6ec2226c).
- AC #2: test_incident_core_members_table_declaration.py (PK/SK strings, no index, no TTL) and test_incident_core_tables_capacity_declaration.py with the fifth table (on-demand under the ceilings, deletion protection, PITR 35, backed up): pass. The local script creates the table; test_bin_dynamodb_create_matches_terraform.py passes.
- AC #3: test_records_task_role_dynamodb_policy_declaration.py: the shared policy has no dynamodb action or table reference; sre-botDynamoDB holds the two statements moved verbatim (table list, the six tables' /index/*), attached to the task role; the shared policy depends_on the attachment. The table list gained only sre_bot_incident_members.
- Gates: ruff clean; targeted tests 43 passed; lint-imports 21 kept; settings key ownership, package shape, test seams, task references ok; terraform fmt and validate (init -backend=false) clean; tflint 7 findings before and after, none in the changed files; full mypy 28 errors in 8 files (main's baseline), none in the changed files.
- M3: deployment.md "Tables" (:28-33) already holds the table rule, so no ADR line is added.
Open: AC #1 after the merge's apply (tf_apply run and its post check; the agent reads them, no human check).

2026-12-18 (Copilot on #2052): the plan's rollback said git revert while the table is empty; deletion protection makes that apply fail on the table delete. Rollback corrected in the plan and the PR body: revert terraform/iam.tf alone for the policy split; the empty table stays; removing it is two PRs (protection off, then delete).

- AC #1 (2026-12-18): #2052 merged as cde17ff5, production /version reports cde17ff5. Terraform Apply run 50329438139 succeeded with its post-apply check passed: sre_bot_incident_members created (PK/SK strings, the keys TASK-165.2.7's members_table declares), sre-botDynamoDB attached to the task role, 'Apply complete! Resources: 4 added, 1 changed, 1 destroyed'. Deploy run 50329438304 succeeded. The table is empty: nothing writes it until TASK-165.2.7 ships with members_enabled on.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-17T17:46:00Z

---

2026-12-17 (TASK-34.2): the shared task policy sre-botSecretsManagerKeyRetrieval (iam.tf) renders to about 5,950 of IAM's 6,144 managed-policy characters after the outbox table. Before adding the incident members table here, split it: the DynamoDB table and index statements into their own policy attached to the task role, as sre-botWorkQueue was split for SQS.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Provisioned the incident members table (sre_bot_incident_members, PK/SK, on-demand under the ceilings, deletion protection, 35-day PITR, backed up) and moved every DynamoDB permission of the task role into its own sre-botDynamoDB policy. Applied to production by #2052 (cde17ff5); the table is empty until TASK-165.2.7 writes it.
<!-- SECTION:FINAL_SUMMARY:END -->
