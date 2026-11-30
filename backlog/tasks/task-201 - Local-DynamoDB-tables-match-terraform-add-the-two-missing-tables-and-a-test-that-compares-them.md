---
id: TASK-201
title: >-
  Local DynamoDB tables match terraform: add the two missing tables and a test
  that compares them
status: Done
assignee:
  - '@me'
created_date: '2026-11-30T15:03:00Z'
updated_date: '2026-11-30T21:22:00Z'
labels:
  - tooling
  - devcontainer
dependencies: []
references:
  - terraform/dynamodb.tf
priority: medium
ordinal: 561000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Found 2026-11-27 and 2026-11-30: .devcontainer/dynamodb-create.sh lacks sre_bot_incident_bindings (hash incident_id, range binding_key, GSI by_conversation on conversation_id, projection ALL), so a local declare fails at attach_conversation, and sre_bot_webhook_inbox (Lane B's table). Nothing compares the script with terraform/dynamodb.tf. Precedent: TASK-83.3 provisions a table locally in its own task. Single PR from main, tooling and tests only. Re-check Lane B's open PRs for the inbox table at pickup.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A test fails when a terraform table, its keys or its indexes are missing from the script
- [x] #2 The ADR that owns it states that a table's own task provisions it locally (file chosen at planning)
- [x] #3 ruff and the targeted tests pass; a local declare attaches its conversation
- [x] #4 Every table of terraform/dynamodb.tf is created by the script with the same key schema and indexes, except one whose code is deleted (aws_access_requests, until TASK-91), and the script stays safe to run on an existing volume
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Planned 2026-11-30 against main a72a7f7a. Single PR from main, devcontainer script, test, CI trigger and one ADR; no app runtime code. AWAITING APPROVAL.

## Findings
F1. Comparing today's script with terraform/dynamodb.tf (11 tables; prototype run against a72a7f7a): 8 match. Missing: sre_bot_incident_bindings, sre_bot_webhook_inbox, aws_access_requests. Differing: webhooks lacks by_instance_ref (added to terraform by Lane B). #1898 queries by_instance_ref, by_due and the inbox, so the ingest and sweeper fail locally until this lands. No open PR of either lane edits the script, terraform/dynamodb.tf or decisions/deployment.md (checked 1888, 1898, 1912, 1913, 1914, 1916).
F2. aws_access_requests is left out on purpose (TASK-25.2.3.2.4, human): dead flow, TASK-91 retires the table. AC #1 says "every table" (OQ1).
F3. .github/workflows/ci_code.yml runs on app/** and itself only, so a PR outside those paths never runs the test. 12 of the 22 commits that touched terraform/ since 2026-09-01 changed no app/ file, #1841 (bindings) and #1899 (inbox, by_instance_ref) among them: the two that caused this drift. The gap is wider than tables: tests already read terraform/authorized_endpoints.json (TASK-163, whose plan counts on terraform/ being present in every pytest run), terraform/templates/sre-bot.json.tpl, Dockerfile, .devcontainer/maxmind-create.sh and decisions/feature-packages.md. No ADR says what triggers CI (OQ2).
F4. Local volumes: webhooks lacks its index (3 items), the inbox is absent, bindings was made by hand with the right keys and index. Codespaces are not rebuilt, so every index must also be added to an existing table (add_gsi_if_missing, already used for incidents).

## Design
The test runs the script for real with a stub aws first on PATH, records the calls, and compares the created tables with terraform parsed as text (regex, as the incidents and bindings drift tests do; no new dependency). Not a regex over bash: the script's own quoting and variables are executed. Prototype under sh (dash, what make dev-setup uses): 0.07 s, finds exactly F1. Generating the tables from terraform was considered: needs an HCL parser as a dependency of the devcontainer shell step; AC #2 already chose a test.
Compared: table name, key schema, attribute types of the keys, index name, key schema, projection. Not compared: capacity and billing mode (no local meaning), TTL (cloud-portability.md: no reader relies on expiry), PITR, deletion protection.

## Steps
1. Red. app/tests/integration/bin/test_bin_dynamodb_create_matches_terraform.py (subprocess, so integration; testing.md budgets). A module fixture writes the stub aws to tmp_path (describe-table answers from a state directory, ResourceNotFoundException otherwise; create-table and update-table are only recorded, NUL-separated), runs the script with sh, HOME and PATH set. Parser guard: the number of parsed tables equals the number of aws_dynamodb_table resources, so a layout the regex cannot read fails instead of passing empty.
   Expect red: bindings and inbox missing, webhooks lacks by_instance_ref.
2. .devcontainer/dynamodb-create.sh: by_instance_ref on webhooks (create branch and add_gsi_if_missing); sre_bot_incident_bindings (incident_id, binding_key, by_conversation); sre_bot_webhook_inbox (item_key; by_due due S + due_at N; by_instance instance_ref S + received_at N), PAY_PER_REQUEST like terraform; add_gsi_if_missing for every index of every table, audit trail included, so test 3 is uniform. Fix the header comment to name what is compared. ~100 lines.
3. .github/workflows/ci_code.yml paths gain terraform/**, .devcontainer/**, Dockerfile and decisions/feature-packages.md (OQ2; re-run the grep for repository paths read by tests at pickup). 4 lines; #1888 edits a distant hunk. decisions/toolchain.md CI gates: one sentence, the test workflow triggers on every path its tests read, plus a Checks line and a Changes line. No open PR edits toolchain.md (checked 2026-11-30).
4. decisions/deployment.md Tables: one bullet "Local copy": the task that adds or changes a table changes .devcontainer/dynamodb-create.sh in the same PR; the script is safe on an existing volume; the test compares keys and indexes; capacity, TTL and protection are not local; a table with no code left is excluded by name with the task that removes it. Plus a Checks line and a decision-log line. deployment.md owns table provisioning; cloud-portability.md (RecordTable against terraform) gains a cross-reference only. Re-read both at pickup.
5. Agent run on the local volume: script twice. Expect webhooks gains by_instance_ref with its 3 items kept, the inbox created, bindings untouched; second run all "already exists". No table or item is deleted.
6. AC #4 evidence: throwaway DynamoDB Local container (docker 29 is available), the script with its endpoint pointed at it (a copy, not the repo file), then attach_conversation through the real IncidentStore; container removed.
7. Gates: ruff, the new test, then full mypy and full pytest once each under the lock; ci_code.yml parsed as YAML; bash -n and sh -n on the script.

## AC traceability
AC #1 -> step 2, tests 1-2 and step 5. AC #2 -> step 1, tests 1-4, CI trigger step 3. AC #3 -> step 4. AC #4 -> steps 5-7.

## Tests
1. every terraform table except the exclusions is created, with its keys, key types and indexes (parametrized by table).
2. on an existing volume with every table present and complete, no create-table or update-table is issued.
3. on an existing table lacking one index, exactly one update-table creates it with terraform's keys (parametrized by index; the stub reports it ACTIVE afterwards, so no wait).
4. the script creates no table that terraform lacks, and each exclusion still exists in terraform (so removing the table there also removes the exclusion, TODO(TASK-91)).
Failure proof: deleting a table block, renaming a key and dropping an index from the script each turn a test red (mutations run by hand, recorded in notes).

## Assumptions and doubts
jq and sh exist on the CI runner (ubuntu-latest ships both; jq is used only by test 3 paths). The image's create-table accepts mixed N and S index keys (verified by step 5). The script still prints a success line when a create fails; unchanged here.

## Size, blast radius, rollback
~100 script lines, 4 CI lines, ~15 ADR lines in 2 records, 1 test file: inside the gate. No production runtime or terraform change: nothing applies. app/tests is not in the deploy workflow's paths-ignore, so the merge builds and deploys an unchanged app. A git revert restores everything; a local volume keeps the new tables, which is harmless. Domain-model evolution: not applicable, no entity changes. No user announcement; a contributor change notice (draft in the session message).

## Open questions (assessed at program scope 2026-11-30)
OQ1 NARROWED. Excluding aws_access_requests follows two human decisions: 2026-09-14 (TASK-25.2.3.2.4: local table removed) and 2026-10-14 (TASK-145.5.1 plan and approval comment: no local table, stays as is). Plan default: excluded by name with TODO(TASK-91), AC #1 reworded. The exclusion list is by name, so a new table is never skipped silently. Left for the human, outside this task: (a) TASK-91 AC #2 expects a terraform destroy, which deployment.md Removal (2026-11-27) forbids (removed block, destroy = false, deleted by a human after the retention question); (b) the two decisions differ on the table's future (retire, or keep for the access feature; packages/access uses sre_bot_access_requests and no app code names aws_access_requests). Neither changes this task.
OQ2 GAP. No record covers it: toolchain.md says every quality command is blocking and testing.md sets a ten-minute budget, neither says which paths run them; doc-2 line 19 settled only that stack layers need no change. Proposed: step 3, with the rule in toolchain.md. Cost: 4 to 6 minutes of CI on a terraform-only PR (recent runs 221 to 360 s). Options: (a, recommended) step 3; (b) only terraform/** and the script, leaving the other reads uncovered; (c) no trigger: 83.3 (people), 147.2 (due index), 140.11 (sparse index) and 34 (outbox) are the next table or index changes that could drift unseen. Related: main has no required checks, so a red run does not block a merge, against toolchain.md "blocking" and doc-2 line 27. Making the job required needs the filter moved off the workflow first, because GitHub leaves a path-skipped required workflow Pending. Proposed for TASK-20, not this task.
OQ3 WITHDRAWN. testing.md permits DynamoDB Local for store semantics; TASK-145.5.1 proved the same script by agent run on DynamoDB Local; no human check without a named risk (human, 2026-11-30). Step 6 stands. Change notice: no action needed, so it goes out the day it ships (change-notice.md).
Design re-checked: applying terraform to DynamoDB Local works (TASK-145.5.1 did it in a scratch config), but the module also holds IAM, backup and ECS resources and remote state, so it needs a module split and production state moves. LocalStack has required an auth token since 2026-03. Capacity is ignored and PITR unsupported by DynamoDB Local, so not comparing them is correct. The script and a comparing test stay.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-11-30 on task-201-local-dynamodb-tables.
- .devcontainer/dynamodb-create.sh: creates sre_bot_incident_bindings and sre_bot_webhook_inbox, adds by_instance_ref to webhooks, and adds any missing index to every existing table (audit trail included).
- app/tests/integration/bin/test_bin_dynamodb_create_matches_terraform.py (13 tests): runs the script under sh with a stub aws and compares with terraform/dynamodb.tf; aws_access_requests is the one named exclusion, TODO(TASK-91).
- ci_code.yml also triggers on terraform/**, .devcontainer/**, Dockerfile and decisions/feature-packages.md.
- decisions: deployment.md (Local copy), toolchain.md (CI trigger rule), cloud-portability.md (cross-reference), testing.md (moto is a dependency).
Evidence: red first (9 failed, 4 passed), then 13 passed. Six mutations of the script (table dropped, key renamed, index dropped, key type, no index on an existing table, projection) each turn a test red. Local volume: webhooks gained by_instance_ref with its 3 items, the inbox was created, 3 bindings kept; a second run created nothing. Throwaway DynamoDB Local: with main's script attach_conversation fails with ResourceNotFoundException; with this one it succeeds, repeats, and by_conversation finds the binding.
Gates on main a72a7f7a plus the change: ruff clean, mypy 32 errors in 10 files (the baseline; tests are excluded from mypy), import contracts 16 kept, settings key ownership, package shape and test seams pass, pytest 8540 passed. Afterwards one sentence of toolchain.md changed. Rebased clean onto main d752846b (#1898): the new test, the webhooks capability tests and the tooling tests pass (362); the full suite was not rerun there.
Found: 11 of 22 terraform commits since 2026-09-01 ran no test (12 changed no app/ file, one of those matched ci_code.yml). No human check is open.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-30T20:58:00Z

---

2026-11-30 (human ask): OQ1-OQ3 assessed against the ADRs, the open backlog docs and prior and upcoming tasks. OQ1 narrowed (prior decisions 2026-09-14 and 2026-10-14 settle the exclusion), OQ2 is an ADR gap (proposed rule in toolchain.md, wider CI trigger), OQ3 withdrawn. Conflicts found outside this task and proposed to the human: TASK-91 AC #2 against deployment.md Removal; main has no required checks against toolchain.md; TASK-50 and the testing.md moto line look stale (moto is already a dev dependency).

---

created: 2026-11-30T21:05:00Z

---

2026-11-30 (human): plan approved, AC #1 reworded (it is now the last AC), OQ2 a, the aws_access_requests table is retired (TASK-91), the TASK-91, TASK-20 and TASK-50 changes approved.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The local DynamoDB script creates every terraform table except the retired aws_access_requests, with its keys and indexes, also on an existing volume. A test compares the two, and CI runs it when either side changes.
<!-- SECTION:FINAL_SUMMARY:END -->
