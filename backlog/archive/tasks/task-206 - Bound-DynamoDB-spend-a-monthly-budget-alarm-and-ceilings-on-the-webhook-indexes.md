---
id: TASK-206
title: >-
  Bound DynamoDB spend: a monthly budget alarm, and ceilings on the webhook
  indexes
status: Done
assignee: []
created_date: '2026-12-08T19:59:00Z'
updated_date: '2026-12-09T13:51:00Z'
labels:
  - terraform
  - cost
  - dynamodb
dependencies: []
references:
  - decisions/deployment.md
  - terraform/variables.tf
  - terraform/alarms.tf
  - terraform/sns.tf
  - >-
    https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html
  - >-
    https://aws.amazon.com/blogs/database/introducing-configurable-maximum-throughput-for-amazon-dynamodb-on-demand/
priority: medium
ordinal: 575000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Created 2026-12-08 (human, Lane B row 22.6d session). decisions/deployment.md (Capacity) makes every DynamoDB table on-demand under the dynamodb_max_read_request_units and dynamodb_max_write_request_units ceilings (default 1000 each), and calls the ceiling a cost bound. It bounds the request rate, not the monthly spend: a table held at its write ceiling for a month costs on the order of a thousand dollars or more, and nothing alerts. terraform has no AWS Budgets alarm or cost anomaly monitor. On-demand stays: at this app's traffic it costs no more than the provisioned tables it replaces, and provisioned tables throttled a production batch (2026-11-26).

Scope:
- A monthly AWS Budgets cost budget filtered to DynamoDB, with actual and forecast notifications at thresholds from typed terraform variables (amount and percentages with defaults; no plain constants), delivered to the existing cloudwatch_warning SNS topic (its policy allows the budgets service to publish).
- Size the ceiling defaults to the measured peak with headroom: read the tables' ConsumedReadCapacityUnits and ConsumedWriteCapacityUnits maxima over the last 30 days (read-only, local AWS), record totals only, and lower the defaults if the peak allows; a backfill or upgrade run that needs more raises them in its own PR.
- deployment.md Capacity: the ceiling bounds the rate; the budget alarm bounds the spend; the variables and how a deployment changes them.

Production-changing (new terraform resources, possibly lower ceilings): states its blast radius and one-revert rollback. Nothing in the app changes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A monthly DynamoDB cost budget exists in terraform with actual and forecast notifications to the cloudwatch_warning topic; amount and thresholds are variables with defaults
- [x] #2 The topic and key policies let the budgets service publish under source conditions, and the apply creates the notifications (Budgets refuses a topic it cannot publish to); a read-only post-apply check lists the budget and its notifications
- [x] #3 The ceiling defaults are set from the measured 30-day peak with stated headroom (totals only in the notes), or kept with the reason
- [x] #4 decisions/deployment.md Capacity records the budget alarm as the spend bound beside the rate ceiling, with a dated Changes line
- [x] #5 terraform fmt and validate pass; the PR states blast radius and the one-revert rollback
- [x] #6 The webhook tables' global secondary indexes carry the two ceiling variables, with a declaration test
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-08, program-scope assessment; awaiting approval). Single PR from origin/main, production-changing terraform; nothing in the app changes.

Waits on: 18.L11c.1 and 18.L11c.2 applied green. TASK-205 (#1945) merged and its Terraform Apply failed ("DeletionProtection modification must be the only operation in the request"); every apply re-attempts it until Lane A's fix lands, so a TASK-206 merge before then would apply partially beside a failing plan. 18.L11c.1 also proves, in production, the shape step 4 uses (table and index ceilings in one apply).

Before implementation (human, read-only): zsh tmp/task-206/measure.zsh. Totals only: per table and index peaks, throttles and items; DynamoDB cost by month and the worst day; the Cost Explorer SERVICE value; counts of budgets and anomaly monitors; the warning topic's policy principals, encryption and whether its subscription is the bot's own endpoint (the alert renders only through the bot's budget-notification sender kind); on-demand maximum-throughput throttles over 30 days.

1. terraform/variables.tf: dynamodb_monthly_budget_usd (number, validation > 0; default twice the highest full month of the last three, rounded up to 10, at least 10), dynamodb_budget_actual_alert_percentages (list(number), default [80, 100]), dynamodb_budget_forecast_alert_percentages (list(number), default [100]); each percentage in (0, 1000]. Ceiling defaults stay 1000 (AC #3, kept with the reason): the incident tables' 30-day history is provisioned at 2 units, the 18.L12 upgrade rerun has not run on on-demand, and with the budget the ceiling's job is the rate bound only. Lowering is revisited only if the budget alarm fires or a measured on-demand month shows a peak far below.
2. terraform/budgets.tf (new): aws_budgets_budget "dynamodb", COST, MONTHLY, cost_filter Service = the measured SERVICE value, one dynamic notification per actual and per forecast percentage (GREATER_THAN, PERCENTAGE), subscriber_sns_topic_arns = cloudwatch_warning; billing tags.
3. terraform/sns.tf: aws_sns_topic_policy on cloudwatch_warning with the default owner statement kept as it is (CloudWatch alarms publish through it) plus sns:Publish for budgets.amazonaws.com under aws:SourceAccount and aws:SourceArn arn:aws:budgets::<account>:*; the KMS key policy gains kms:Decrypt and kms:GenerateDataKey* for budgets.amazonaws.com under aws:SourceAccount. The existing CloudWatch key statement keeps its shape (tightening it risks alarm delivery; tolerated line).
4. terraform/dynamodb.tf: on_demand_throughput from the two ceiling variables on webhooks by_instance_ref and inbox by_due and by_instance (deployment.md Capacity from #1945 lists them as tolerated until their table's next task; this is Lane B's task on those tables).
5. decisions/deployment.md: Capacity: the ceiling bounds the rate, the monthly budget alarm bounds the spend (variables, thresholds, warning topic; Budgets updates up to three times a day); maximum-throughput throttles are the ceiling working as designed and get no alarm; a batch that needs more raises the ceiling in its own PR. New rule: a service principal in a resource policy (topic or key) is scoped by aws:SourceAccount, and aws:SourceArn where the service sets it (confused deputy). Budgets is an AWS-only seam with no app contract: a move recreates it with the host's budget alerts. Tolerated: the webhook indexes leave the list; the CloudWatch key statement without conditions joins it. Checks: budgets.tf, the two policies. Changes: dated line (TASK-206, human).
6. Test: app/tests/unit/capabilities/webhooks/test_webhooks_tables_capacity_declaration.py, the two webhook tables and their three indexes under the two ceiling variables (as the incident capacity test from #1945). The budget gets no pytest; terraform validate, tflint (local) and tf_plan cover it.
7. .claude/skills/delivery-session/change-notice.md: "Changes that don't count" gains alerts that reach only the team's own alarm channel. No change notice for this PR.

Verification: failing test first; ruff and the targeted test; terraform fmt -check -recursive, terraform init -backend=false and validate, tflint in terraform/; mypy then pytest once each under the flock; the five make checks. The tf_plan comment must show one budget created, one topic policy created, the KMS key and the two webhook tables updated in place, nothing replaced or destroyed.

Blast radius on merge: a new budget (no traffic effect); the warning topic's policy becomes explicit (a wrong owner statement would stop CloudWatch alarm delivery); one KMS key statement added in place; the two webhook tables get index ceilings (online UpdateTable, same shape as 18.L11c.1). Ceilings unchanged. Rollback: one git revert; the apply deletes the budget, resets the topic policy to the default, drops the KMS statement; index maximums may stay set (harmless). Deploy checks: bin/deploy-checks.zsh pre before merge, post after; not in the same deploy window as another terraform merge.

Proposed AC changes: #2 "The topic and key policies let the budgets service publish under source conditions, and the apply creates the notifications (Budgets refuses a topic it cannot publish to); a read-only post-apply check lists the budget and its notifications"; #3 unchanged wording, kept-with-reason path; new #6 "The webhook tables' indexes carry the two ceilings, with a declaration test". The task closes with a successful apply and the post-apply listing; the first real alert is not a gate.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08: plan v2 approved by the human (Q1-Q9 as recommended): ceilings stay 1000 with the reason; webhook index ceilings in scope; service-principal source-condition rule in deployment.md; change-notice.md excludes alerts to the team's own channel; AC #2 reworded, AC #6 added. Waits on 18.L11c.1 and 18.L11c.2 applied green before merge.

2026-12-08 measurement (tmp/task-206/measure.zsh, read-only, totals only): highest 1-minute rate on any table or index over 15 days 3.82 write and 1.77 read units per second (5-minute over 30 days: 0.76 and 0.43); throttled requests 0; on-demand maximum-throughput throttles 0; DynamoDB cost 0 USD in each of the last three months and the worst day; 2 budgets in the account, none on DynamoDB; 0 cost anomaly monitors; the warning topic is encrypted, has one policy statement (the default) and one confirmed subscription, to the bot's own host.
AC #3: ceilings kept at 1000. The incident tables were provisioned at 2 units through the window and the 18.L12 rerun has not run on on-demand, so the peak does not size them; with the budget the ceiling only bounds the rate. Budget default 10 USD (twice the highest month, at the 10 USD floor).
Implemented: terraform/budgets.tf (budget, dynamic actual and forecast notifications to cloudwatch_warning, depends on the topic and key policies); terraform/variables.tf (three budget variables with validations); terraform/sns.tf (aws_sns_topic_policy with the default owner statement and BudgetsPublish under aws:SourceAccount and aws:SourceArn; KMS statement for budgets under the same conditions); terraform/dynamodb.tf (ceilings on by_instance_ref, by_due, by_instance); decisions/deployment.md (Capacity names the rate bound, new Spend bullet, Resource policies paragraph, tolerated CloudWatch key statement, two Checks lines, Changes line); change-notice.md excludes alerts to the team's own channel; test_webhooks_tables_capacity_declaration.py (failed on the three indexes first, then passed).
Verified: terraform fmt -check -recursive clean; terraform init -backend=false and validate: valid; tflint: 7 warnings, all in untouched files (oidc_roles.tf, sg.tf, waf.tf, main.tf); ruff clean; the webhook and incident capacity tests and the local-copy drift test pass (33 passed); make check-import-contracts, check-settings-key-ownership, check-test-seams, check-task-references pass; check-package-shape fails only on capabilities/audit, a bytecode-only directory left by the #1946 branch (no source on this branch).
Open: AC #2 after the apply: a read-only listing of the budget and its three notifications and the topic policy statements; then Done. Merge waits on 18.L11c.2 applied green.

Gates 2026-12-08 (cd app, under flock, sequential): mypy . --exclude .venv: Found 30 errors in 9 files, all untouched (features/incident/core/adapters/google_calendar.py, infrastructure/i18n/resolvers.py and service.py, modules/role/role.py, modules/webhooks/*), the same baseline the 22.6d session recorded; none in this change. pytest tests --ignore=tests/smoke: 9612 passed, 1 failed: test_bin_package_shape_check::test_the_repository_tree_matches_its_baseline on capabilities/audit:readme-missing, the bytecode-only directory left by the #1946 branch (no source on this branch); rerun after its removal.

Plan comment read 2026-12-08 (human): add aws_budgets_budget.dynamodb and aws_sns_topic_policy.cloudwatch_warning; update the two webhook tables, aws_kms_key.sns_cloudwatch and aws_iam_policy.sre-bot_secrets_manager; nothing replaced or destroyed. The IAM policy line is a deferred read: its document reads every table ARN, so an update to any listed table defers it to apply, and the ARNs do not change (the 2026-12-08 21:01 apply showed the same line and ended 0 added, 4 changed, the four tables only). Expected apply: 2 added, 3 changed, 0 destroyed.

Review (Copilot, #1948, two threads): an empty actual or forecast percentage list passed the validation and left the budget without that alert; each list now also requires length > 0. Exercised in a scratch module holding only the budget variables: defaults plan clean; [] for either list and [0] are refused with their messages. terraform fmt and validate pass.

2026-12-09 AC #2 verified after the apply (#1948 merged 2026-12-08, ae25230b; Terraform Apply success: 2 added, 3 changed, 0 destroyed). Read-only post-apply listing (human, local AWS; totals only): one COST MONTHLY budget, limit 10 USD, one service filter value; 3 notifications (ACTUAL 80 and 100, FORECASTED 100, PERCENTAGE), each with 1 SNS subscriber, the warning topic; topic policy 2 statements: the default owner statement and BudgetsPublish for the budgets service under aws:SourceAccount and aws:SourceArn.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
A monthly AWS Budgets cost budget on DynamoDB (default 10 USD; actual alerts at 80 and 100 percent, forecast at 100) publishes to the cloudwatch_warning topic, whose topic and KMS key policies let the budgets service publish under source conditions. The webhook tables' three indexes carry the on-demand ceiling variables, with a declaration test. Ceiling defaults stay 1000 (the measured peak does not size them yet; the budget bounds spend). deployment.md Capacity names the ceiling as the rate bound and the budget as the spend bound, and adds the resource-policy source-condition rule. Applied green (2 added, 3 changed, 0 destroyed); the post-apply listing confirmed the budget, its three notifications and the topic policy.
<!-- SECTION:FINAL_SUMMARY:END -->
