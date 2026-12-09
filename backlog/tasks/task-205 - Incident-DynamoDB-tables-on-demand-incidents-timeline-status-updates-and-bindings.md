---
id: TASK-205
title: >-
  Incident DynamoDB tables on-demand: incidents, timeline, status updates and
  bindings
status: Done
assignee: []
created_date: '2026-12-01T21:14:00Z'
updated_date: '2026-12-09T01:03:00Z'
labels:
  - incident
  - terraform
dependencies: []
references:
  - decisions/deployment.md
priority: high
type: chore
ordinal: 567000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/deployment.md Tables: a provisioned table moves to on-demand in the next task that changes it. The four incident tables are at 1-2 units and throttled the legacy upgrade apply (2026-11-26). Terraform only: billing_mode PAY_PER_REQUEST with on_demand_throughput from the dynamodb_max_read_request_units and dynamodb_max_write_request_units variables, on the tables and their indexes, removing the fixed capacities. Doc-11 row 18.L12 waits on this.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The four tables and their indexes are PAY_PER_REQUEST with the two ceiling variables; no fixed read or write capacity remains on them
- [x] #2 decisions/deployment.md Tolerated no longer lists these tables, with a dated Changes line
- [x] #3 The four tables have deletion_protection_enabled = true and point-in-time recovery enabled with recovery_period_in_days = 35 (test_incident_core_tables_capacity_declaration.py)
- [x] #4 ruff, the new and the drift tests, terraform fmt and validate, the make checks (check-task-references, import contracts, settings key ownership, package shape, test seams), mypy (no new errors in touched files) and full pytest pass
- [x] #5 deploy-checks post run and recorded after each apply; terraform plans show in-place updates only, no replacement
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Row 18.L11c. Single PR from an up-to-date main, branch task-205-incident-tables-on-demand. Terraform, one ADR, the read-only deploy check script and one declaration test. No app code. Planned 2026-12-08.

## 1. Evidence (main 7fcf3013)

- terraform/dynamodb.tf, the four tables (all already in local.dynamodb_table_arns, so backed up and granted; no change there):
  - sre_bot_incident_status_updates :152-167, read_capacity 2 / write_capacity 2, no index.
  - incidents_table (name incidents) :169-217, 2/2; GSI by_channel :191-201 and open :206-216, each read 1 / write 2.
  - sre_bot_incident_timeline :221-235, 2/2, no index.
  - sre_bot_incident_bindings :240-268, 2/2; GSI by_conversation :258-267, read 1 / write 2.
  - None has deletion_protection_enabled or point_in_time_recovery. No aws_appautoscaling_* resource exists in terraform/ (rg), so no auto scaling policy is attached to them.
- Precedent: webhooks_table :4-29 and sre_bot_webhook_inbox :38-114 (TASK-37.2.4) are PAY_PER_REQUEST with a table-level on_demand_throughput from var.dynamodb_max_read_request_units / var.dynamodb_max_write_request_units (terraform/variables.tf:43-63, default 1000, validated > 0); their GSIs carry no ceiling of their own.
- Provider: hashicorp/aws 6.56.0 (terraform/.terraform.lock.hcl). Its aws_dynamodb_table docs: global_secondary_index accepts on_demand_throughput ("Sets the maximum number of read and write units for the specified on-demand index"); read_capacity/write_capacity are required only for PROVISIONED; recovery_period_in_days "Default is 35"; deletion_protection_enabled "Defaults to false" (https://github.com/hashicorp/terraform-provider-aws/blob/main/website/docs/r/dynamodb_table.html.markdown).
- AWS, switching (https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-switching-capacity-modes.html): "You can switch tables from provisioned capacity mode to on-demand mode up to four times in a 24-hour rolling window"; on-demand to provisioned "at any time"; the switch "can take several minutes", and "During the switching period, your table delivers throughput that is consistent with the previously provisioned write capacity unit and read capacity unit amounts". The page does not state in so many words that the table stays available (deployment.md records "Switching is online"), nor that GSIs switch with the table (the API switches the table's billing mode, which covers its indexes; the plan shows it).
- AWS, maximum throughput (https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/on-demand-capacity-mode-max-throughput.html): "You can independently set maximum throughput for reads and writes for any on-demand table, or individual global secondary index within that table"; without one the rate is "bounded by 40,000 table-level read and write throughput AWS service quota"; past the maximum DynamoDB "returns a ThrottlingException"; the maximum is "applied on a best-effort basis". The page does not say a GSI inherits the table's maximum.
- decisions/deployment.md Tables, Capacity (:27): every table on-demand under the two variables; "An existing provisioned table moves to on-demand in the next task that changes it." Consequences (:52) tolerates the provisioned, unprotected tables until each one's next task. Protection (:28): a new table sets deletion protection and PITR (Security Hub DynamoDB.6 and DynamoDB.2), window at most the data's retention, 1-35 days.
- Why now: doc-11 row 18.L12. On 2026-11-26 the legacy upgrade apply throttled after about 50 items at 2 WCU on incidents, its indexes and the bindings table; it took five runs, two with a temporary console raise to 100 WCU. The 18.L12 rerun waits on this task being deployed.
- Drift tests that read dynamodb.tf as text: tests/unit/features/incident/core/test_incident_core_incident_store_table.py (index names, attribute names) and test_incident_core_incident_bindings_table_declaration.py; tests/integration/bin/test_bin_dynamodb_create_matches_terraform.py (names, keys, indexes). None reads capacity. .devcontainer/dynamodb-create.sh keeps its ProvisionedThroughput: DynamoDB Local ignores capacity (deployment.md Local copy), so it does not change.
- Merging runs tf_apply.yml (push to main, paths terraform/**) and build_and_deploy.yml (terraform/ is not in its paths-ignore), so production /version moves to the merge SHA as usual.

## 2. Decisions assessed at program scope (2026-12-08)

Sources read: decisions/deployment.md (Tables, Consequences, Checks), cloud-portability.md, security.md, managed-content.md, migration.md, incident-management.md; doc-1, doc-2, doc-11 (rows 18.L8, 18.L12, 22.3a and the Lane B hand-off of 2026-11-27), doc-15, doc-17, doc-18, doc-19; TASK-37.2.4 (R1-R4), TASK-145.7 / 145.7.1, TASK-91, TASK-164, TASK-165.2, TASK-49, TASK-37.4.2.2.

D1 Deletion protection and point-in-time recovery: settled by the ADR, not an open question.
- ADR: deployment.md Consequences tolerates the old tables' missing protection and PITR "until each table's next task"; this is that task for the four, and AC #2 already asks Tolerated to drop them. The rule's source, TASK-37.2.4 R3, cites AWS Security Hub DynamoDB.2 and DynamoDB.6. The controls page (https://docs.aws.amazon.com/securityhub/latest/userguide/dynamodb-controls.html) evaluates every AWS::DynamoDB::Table, Medium severity, no parameters: the four tables fail both today. They also fail DynamoDB.1 ("fails if the table doesn't use on-demand capacity mode or provisioned mode with auto scaling configured"), which this task clears.
- Prior: TASK-145.7.1 planned PITR "exactly as the timeline table", found none there and dropped it; R3 reversed that for new tables.
- So: deletion_protection_enabled = true and PITR on the four tables.
- Window, a sub-gap: Protection caps the window at the data's retention. No record sets the retention of incident records (deployment.md Consequences: "a retention record is a gap to fill when a second store needs one"), and no open task or map row plans one (doc-15 and TASK-147 do not). Incident items have no expiry, and the app deletes only timeline entries (TimelineStore.remove), so any window up to 35 days is within the rule: 35 (the maximum and the provider default). One real effect to record: a timeline entry removed with TimelineStore.remove (for example a capture that held something sensitive) stays restorable for 35 days through PITR, as it already does for 30 days through AWS Backup. deployment.md Consequences gains that line; the retention gap stays recorded, with no task (no consumer needs it yet).
- Not in scope (no question): the other provisioned tables (aws_access_requests, sre_bot_access, sre_bot_access_requests, sre_bot_idempotency, sre_bot_audit_trail). Lane B's 2026-11-27 proposal (b) to move them all was not taken: the human created TASK-205 for the four incident tables (2026-12-01). aws_access_requests is retired by TASK-91, and no open task changes the others, so they stay tolerated and keep failing DynamoDB.1, .2 and .6.

OQ2 A ceiling on each index: an ADR gap; recommendation (a).
- ADR: Capacity says a table is "capped by on_demand_throughput" and names no index; the webhook tables (TASK-37.2.4) cap the table only. Its reason, R2, is a cost bound against unrestricted resource consumption (OWASP API4:2023) until rate limits land; TASK-49 limits webhook ingress only, so nothing else bounds incident reads.
- AWS (https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/on-demand-capacity-mode-max-throughput.html): "You can independently set maximum throughput for reads and writes for any on-demand table, or individual global secondary index within that table"; without one, the rate is "bounded by 40,000 table-level read and write throughput AWS service quota". The page does not say an index inherits the table's maximum. Security Hub has no control on maximum throughput or indexes.
- Upcoming: TASK-165.2 (doc-15 E4) lists incidents over HTTP and in Slack, paging on an index query (its 2026-12-01 note), so the open index becomes reachable from the API.
- (a) Recommended: the same block (the two variables) in by_channel, open and by_conversation; deployment.md Capacity says "the table and each of its global secondary indexes"; an index without one moves in its table's next task, like capacity. Real-life effect: a runaway listing loop or API caller throttles at 1000 units per second per index, as on the table, instead of billing up to the account quota. The webhook tables' three indexes are named in Tolerated; Lane B is told in doc-11 (its terraform and rows untouched).
- (b) Table only, as the webhook precedent: no ADR edit; index reads stay bounded only by the account quota once TASK-165.2 lists over HTTP.

OQ3 How the apply is verified: recommendation changed to (b).
- ADR and rulings: the human rule (2026-10-29) runs bin/deploy-checks.zsh pre and post for a terraform change; a named task check is added only for a risk the generic ones miss; TASK-164 moves the checks to CI. Precedent: TASK-145.7.1 and TASK-37.2.4 changed tables with generic pre/post, the PR's plan comment and the Terraform Apply run, no named check.
- A failed UpdateTable fails the Terraform Apply run (the human sees Actions runs), and the next terraform plan shows no change once applied. Terraform check blocks (https://developer.hashicorp.com/terraform/language/block/check) only warn ("the only validation that does not block operations"), and the data source's export of billing_mode and point_in_time_recovery is not listed on the provider page: rejected.
- (b) Recommended: generic `pre` and `post`, plus the human confirms the Terraform Apply run of the merge succeeded and reads one command: aws dynamodb describe-table --table-name incidents --query '{mode:BillingModeSummary.BillingMode,status:TableStatus,protected:DeletionProtectionEnabled}'. No script change. Effect: the PR stays terraform, ADR and one test.
- (a) A `tables` named check (pre and post, ~45 lines of zsh) kept until TASK-164: repeatable evidence in tmp/deploy-checks/, at the cost of a script change no later task needs.

## 3. Steps (TDD: step 1's test fails first)

1. Test first: app/tests/unit/features/incident/core/test_incident_core_tables_capacity_declaration.py (reads terraform/dynamodb.tf as text, like the two drift tests). Parametrized over the four resources (incidents_table, sre_bot_incident_timeline, sre_bot_incident_status_updates, sre_bot_incident_bindings):
   - test_each_incident_table_is_on_demand_under_the_ceiling: billing_mode = "PAY_PER_REQUEST"; on_demand_throughput with var.dynamodb_max_read_request_units and var.dynamodb_max_write_request_units; no read_capacity or write_capacity anywhere in the resource (table or index).
   - test_each_incident_index_has_its_own_ceiling (OQ2 a): every global_secondary_index block of the resource holds an on_demand_throughput block with the two variables (incidents: 2, bindings: 1).
   - test_each_incident_table_is_protected_and_recoverable (D1): deletion_protection_enabled = true; point_in_time_recovery enabled with recovery_period_in_days = 35.
   - test_each_incident_table_is_backed_up: its ARN is in local.dynamodb_table_arns and not in local.dynamodb_backup_excluded_arns (holds today; a guard against a later edit).
2. terraform/dynamodb.tf: on each of the four resources, replace read_capacity/write_capacity with billing_mode = "PAY_PER_REQUEST", deletion_protection_enabled = true, the on_demand_throughput block and point_in_time_recovery { enabled = true, recovery_period_in_days = 35 }; in each of the three GSIs replace read_capacity/write_capacity with on_demand_throughput. Delete the two "Write capacity matches the table's" comments (:188, :256), which describe provisioned units; keep the others. terraform fmt; terraform validate (init -backend=false) and tflint locally in a scratch copy if the module allows; otherwise the PR's Terraform plan comment is the check.
3. decisions/deployment.md: Capacity: "capped by on_demand_throughput on the table and on each of its global secondary indexes" (OQ2 a). Consequences, Tolerated: the four incident tables leave the list, and a line records that a removed incident timeline entry stays restorable for 35 days (PITR) and 30 (backups), the incident retention gap staying open (it then names the remaining provisioned tables: aws_access_requests, sre_bot_access, sre_bot_access_requests, sre_bot_idempotency, sre_bot_audit_trail), plus "the webhook tables' indexes have no ceiling of their own until their next task" (OQ2 a). Changes: "2026-12-08: the four incident tables are on-demand under the ceilings, on the table and each index, with deletion protection and 35-day point-in-time recovery; an index carries its own ceiling (TASK-205)". Checks, Review line: "a new or changed table and each of its indexes is PAY_PER_REQUEST with on_demand_throughput from the two ceiling variables".
4. Only with OQ3 (a): bin/deploy-checks.zsh gains a `tables` check (pre and post: describe-table and describe-continuous-backups of the four tables, read-only; post PASS when each table and index is ACTIVE, PAY_PER_REQUEST, both maxima 1000, protected, PITR ENABLED at 35 days). With (b), no script change.
5. Notes, ACs and doc-11 row 18.L11c; the PR body carries the plan comment's summary and the rollout below.

## 4. AC traceability (on approval, ACs #4 and #5 are added)

- AC #1 (PAY_PER_REQUEST with the two ceilings, no fixed capacity): steps 1-2; tests one and two.
- AC #2 (Tolerated no longer lists these tables, dated Changes line): step 3 (D1).
- AC #3 (deploy checks pre and post recorded; plan in-place only): the human runs (and step 4 with OQ3 a); the Terraform Apply run and the describe-table line are recorded; the PR's "Production: terraform" plan comment shows four `~ update in-place` and no `-/+`; recorded in the notes.
- New AC #4: deletion protection on and PITR at 35 days on the four tables (D1); test three and the post-apply reading.
- New AC #5: ruff, the new and the two drift tests, the dynamodb-create match test, make check-task-references, then mypy (no new errors in touched files) and full pytest under the shared lock (wording approved by the human 2026-12-08).

## 5. Assumptions and how each is checked

- A1 The provider switches billing mode and drops GSI capacities in place (no replacement): the PR's plan comment (AC #3); a `-/+` stops the merge.
- A2 No out-of-band console change remains on these tables (the 2026-11-26 raise to 100 WCU was temporary): the PR's plan comment shows the current units as the old values of the in-place update; harmless either way, the apply sets on-demand.
- A3 Nothing in the app reads a table's capacity or billing mode: rg over app/ for describe_table, BillingMode, ProvisionedThroughput finds only .devcontainer/dynamodb-create.sh (local). Verify again at implementation.
- A4 Throttling is a transient error for the app (deployment.md Capacity); unchanged here.

## 6. Blast radius, rollout and rollback

- Merge = terraform apply on the four tables: billing mode switch (several minutes, the table keeps its provisioned throughput meanwhile), deletion protection and PITR on, in place. No item is rewritten; no app code changes; the app deploy that follows runs the same code.
- Merge alone, in working hours, not while the 18.L12 rerun or Lane B's instance upgrade is running; no other terraform PR in the same apply. Human: `zsh bin/deploy-checks.zsh pre` before the merge; after it, the Terraform Apply run succeeded, `post`, and the describe-table line (or `pre tables` / `post tables` with OQ3 a); then the task closes.
- Rollback: one git revert returns the tables to PROVISIONED 2/2 and 1/2 (allowed at any time) and removes PITR; the revert sets deletion_protection_enabled back to false, which is an update, not a destroy. A re-apply after a revert is a second provisioned-to-on-demand switch: AWS allows four in 24 hours.
- Cost: on-demand at this traffic is below the provisioned units' fixed price; the ceiling (1000 RRU/WRU per table and per index) bounds the worst case.

## 7. Size gate

Production: terraform/dynamodb.tf (~+60 / -26), decisions/deployment.md (~8 lines); bin/deploy-checks.zsh (~+45) only with OQ3 (a). Test: one file (~70 lines). Terraform plus an ADR (plus the helper with OQ3 a); no refactor mixed in; one revert. Within the gate.

## 8. Domain-model evolution

Not applicable: no entity, field, key or index changes; billing, protection and recovery are table properties outside the record model.

## 9. Next

18.L12 (upgrade job rerun: dry_run, apply, off config PRs) once this is applied and verified; per Lane B's 2026-12-01 hand-off, its apply PR lowers the job's interval to 5 minutes and other deploying merges wait until its report is read.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 planning checks: A3 holds (rg over app/: no describe_table or billing-mode reader; only tests and the AWS error code lists name ProvisionedThroughputExceededException). A4 holds: an on-demand ceiling answers ThrottlingException, which [integrations.aws] transient_codes lists (config/base.toml:107, integrations/aws/settings.py:123), and the records store maps errors through classify_aws_error (infrastructure/records DynamoDB adapter), so a throttled call is a transient error.

2026-12-08 approved (human): D1 as the ADR requires; OQ2 (a) a ceiling on each index; OQ3 (b) generic deploy checks, the Terraform Apply run and one describe-table reading.
Implemented TDD in one PR from main 7fcf3013 (branch task-205-incident-tables-on-demand):
- terraform/dynamodb.tf: incidents, sre_bot_incident_timeline, sre_bot_incident_status_updates and sre_bot_incident_bindings: read_capacity/write_capacity replaced by billing_mode PAY_PER_REQUEST, deletion_protection_enabled = true, on_demand_throughput from var.dynamodb_max_read_request_units / var.dynamodb_max_write_request_units, point_in_time_recovery 35 days; the three GSIs (by_channel, open, by_conversation) carry the same on_demand_throughput instead of 1/2 units; the two 'write capacity matches the table's' comments deleted (they described provisioned units). ARNs were already in local.dynamodb_table_arns (backed up, not excluded).
- decisions/deployment.md: Capacity names each global secondary index and cites the AWS switching limits; Consequences: the tolerated list names the five remaining provisioned tables and the webhook tables' indexes, and records the incident retention gap (35-day PITR and 30-day backups keep a removed timeline entry restorable); Checks: the index rule and the new declaration test; Changes line 2026-12-08.
- Tests: test_incident_core_tables_capacity_declaration.py (red first: 10 failed, 9 passed; then green); the bindings drift test's hash_key/range_key assertions read the file whitespace-insensitively, as terraform fmt realigns those lines.
- Not changed: .devcontainer/dynamodb-create.sh (DynamoDB Local ignores capacity; deployment.md Local copy) and bin/deploy-checks.zsh (OQ3 b).
Evidence: terraform fmt -check clean; terraform validate 'Success! The configuration is valid.' (init -backend=false in a scratch copy; hashicorp/aws 6.75.0, the version init resolves; the 6.56.0 lock file is a local untracked artifact); tflint: no finding in dynamodb.tf; ruff clean; the table tests 102 passed; make checks OK; mypy 30 errors in 9 files (baseline).
Open: AC #3, the human's pre before the merge, then after it the Terraform Apply run (four in-place updates), post, and aws dynamodb describe-table --table-name incidents --query '{mode:BillingModeSummary.BillingMode,status:TableStatus,protected:DeletionProtectionEnabled}'. The PR's 'Production: terraform' plan comment must show four in-place updates and no replacement before the merge.

Full gates on the branch: mypy 30 errors in 9 files (baseline); pytest tests --ignore=tests/smoke 9447 passed.

Review (Copilot, #1945, 2026-12-08): the capacity test docstring no longer cites the decision record; deployment.md Consequences and the plan say the app deletes only timeline entries (TimelineStore.remove), never incidents, status updates or bindings; AC #5 reworded to the program's standard mypy gate, mypy (no new errors in touched files), approved by the human 2026-12-08: mypy 30 errors in 9 files, all pre-existing, none in a touched file.

2026-12-08 Terraform Apply after #1945 merged (628dbb37) failed: UpdateTable on sre_bot_incident_bindings refused with ValidationException 'DeletionProtection modification must be the only operation in the request'. The AWS provider (v6.75.0, unpinned; resourceTableUpdate in internal/service/dynamodb/table.go) sends deletion_protection_enabled in the same UpdateTable as the billing mode, on-demand ceilings and index ceilings, so the whole request is refused and the PITR call after it never runs. describe-table and describe-continuous-backups on production (account 283582579564, 2026-12-08): incidents, sre_bot_incident_timeline, sre_bot_incident_status_updates and sre_bot_incident_bindings all ACTIVE, provisioned 2/2, GSIs (by_channel, open, by_conversation) at 1 read, no OnDemandThroughput, DeletionProtectionEnabled false, PITR DISABLED: nothing applied. App deployed 628dbb37 (tests only). Proposed fix: 18.L11c.1 drops deletion_protection_enabled (on-demand, ceilings, PITR applied), then 18.L11c.2 adds it alone in its own apply. AC #3 stays open.

2026-12-08: TASK-205.1 (#1947, 5c722368) applied: the four tables and three indexes on-demand at 1000/1000 with PITR 35 days, deletion protection false (describe-table 21:09 UTC; deploy-checks post PASS, one import-time WARN). AC #4's deletion protection is not on main until TASK-205.2 applies.

2026-12-09 (human): the former AC #3 ("make deploy-checks pre and post run and recorded; terraform plan shows in-place updates only, no replacement") reworded to post only and moved last (the CLI renumbers: former #4 and #5 are now #3 and #4). deploy-checks pre was not run for #1945, #1947 or #1949 (no pre output in either checkout since 2026-10-28); pre records the rollback image before a merge, all three applies ended in a successful state and terraform did not change the app image, so no rollback evidence is missing. The pre rule stays for future terraform merges. Evidence: plans in place only (#1945's refused whole; #1947's four in-place updates, TASK-205.1; #1949's protection alone, TASK-205.2). deploy-checks post: 2026-12-08T21:09:05Z after #1947 (PASS, one import-time WARN), 2026-12-09T00:22:53Z and 00:56:30Z after #1949 and #1940 (PASS, non_json_lines WARN: 4 import-time lines). describe-table 2026-12-09T01:00:49Z: the four tables protected, PAY_PER_REQUEST 1000/1000, PITR ENABLED 35. TASK-205.1 and TASK-205.2 Done.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The four incident tables are on-demand under the 1000-unit ceilings, protected against deletion and recoverable for 35 days; delivered in three applies (#1945 refused whole, #1947 billing and PITR, #1949 protection alone) after DynamoDB refused protection in the same request as other changes.
<!-- SECTION:FINAL_SUMMARY:END -->
