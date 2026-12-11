---
id: TASK-31.1
title: >-
  Rate-limit store: serverless Valkey cache with IAM auth, endpoint output and
  budget
status: Done
assignee: []
created_date: '2026-12-11T14:22:00Z'
updated_date: '2026-12-11T16:07:00Z'
labels:
  - security
  - terraform
milestone: m-4
dependencies: []
parent_task_id: TASK-31
ordinal: 593000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
SEC.2c.1 (doc-11), first of TASK-31's three PRs (plan v2, approved 2026-12-11, H79). Creates the shared store the RateLimiter adapter (TASK-31.2) connects to: an ElastiCache Serverless Valkey cache in the private subnets, reachable only from the ECS tasks' security group, with IAM authentication (no password user; service-accounts.md workload identity), elasticache:Connect for the task role on that cache and user only, usage caps that bound its cost, an output carrying the endpoint TASK-31.2 copies into production.toml (no SSM name: configuration.md:43 and :45), and a monthly ElastiCache cost budget beside the DynamoDB one. No task definition change: the apply rolls no task.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The cache runs Valkey 8 in the private subnets, reachable only from the ECS tasks' security group on 6379-6380, with an IAM-authenticated user and no password or default user in its user group (plan output)
- [x] #2 The task role may elasticache:Connect on that cache and that user only
- [x] #3 cache_usage_limits cap data storage and ECPUs per second through validated variables; snapshots are off
- [x] #4 The endpoint address and port are a terraform output
- [x] #5 A monthly ElastiCache cost budget alerts the warning topic at the DynamoDB budget's thresholds, default 15 USD
- [x] #6 decisions/deployment.md records the cache's caps and budget
- [x] #7 zsh bin/deploy-checks.zsh pre before the merge and post after the apply are clean (H71)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 section TASK-31.1 (tmp/sec-2c/plan.md, approved 2026-12-11):
1. terraform/elasticache.tf: aws_elasticache_serverless_cache.rate_limit (sre-bot-rate-limit, valkey 8, private subnets, SG rate_limit_store, user group, snapshot_retention_limit 0, cache_usage_limits from variables: data_storage max 1 GB, ecpu_per_second max 1000); aws_elasticache_user.rate_limit (user_id = user_name = sre-bot-rate-limit, valkey, authentication_mode iam, access string on ~sre-bot-rl:* +@all -@dangerous); aws_elasticache_user_group.rate_limit (valkey, that user only); output rate_limit_store_endpoint.
2. terraform/sg.tf: rate_limit_store, ingress tcp 6379-6380 from ecs_tasks only, no egress (the VPC module's NACL already passes 1024-65535 inside the VPC).
3. terraform/iam.tf: elasticache:Connect for the task role on the cache and user ARNs.
4. terraform/budgets.tf and variables.tf: aws_budgets_budget.elasticache (service Amazon ElastiCache, 15 USD default, the DynamoDB thresholds and topic).
5. decisions/deployment.md: the cache's caps and budget.
Checks: terraform fmt and validate; the PR's plan shows only these creations and the role policy, task definition and service unchanged; H71 deploy-checks pre and post. Blast radius: new resources and one task-role statement; revert has no reader.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 implementation (clone /home/vscode/clones/sec2c1-142159 on main 417028ae): terraform/elasticache.tf (serverless cache sre-bot-rate-limit, valkey 8, private subnets, user group with the IAM user sre-bot-rate-limit only, access string on ~sre-bot-rl:* +@all -@dangerous, snapshots off, cache_usage_limits from validated variables, output rate_limit_store_endpoint); sg.tf rate_limit_store (6379-6380 from ecs_tasks only, no egress); iam.tf elasticache:Connect on the cache and user ARNs in the task role's policy document; budgets.tf sre-bot-elasticache-monthly (15 USD, the DynamoDB budget's percentage variables reused so both budgets alert alike); deployment.md Rate-limit store paragraph and Changes line. No task definition or SSM change. Checked: terraform fmt and validate (aws provider 6.75.0, -backend=false); make check-task-references; the terraform-reading tests (edge allow-list, dynamodb-create drift, env coverage, table capacity declarations) 50 passed. AC #1 is checked on the PR's Terraform Plan, AC #7 after H71. Valkey ACL commands the moving-window script and cluster client need are first exercised by TASK-31.2's probe; a refusal there is a one-line access-string change.

AC 1: the PR's Terraform Plan (5 to add, 1 in place, 0 to destroy) and the Terraform Apply on main 8c02fb2e (run 48818477889, 2026-12-11 15:54 UTC: Apply complete, 5 added, 1 changed, 0 destroyed; the Valkey user group with no default user was accepted; rate_limit_store_endpoint = sre-bot-rate-limit-bbqpsb.serverless.cac1.cache.amazonaws.com:6379). AC 7: deploy-checks pre 15:50 UTC clean (rollout COMPLETED, 2/2 tasks, 0 error lines in 24 h; rollback tag 64e79c3e-2026-12-11); post 16:06 UTC rollout, boot_errors, runtime_errors, slack_up and version PASS, non_json_lines WARN with the standing 6 plain boot lines (debug built_conditional_write_store and a starlette import warning), also present on every post since 2026-11-27. No task rolled. Closed in TASK-31.2's PR.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The rate-limit store exists: ElastiCache Serverless for Valkey 8 (sre-bot-rate-limit) in the private subnets, reachable only from the ECS tasks' security group, with one IAM-authenticated user confined to the limiter's key prefix, elasticache:Connect for the task role on that cache and user only, usage caps through validated variables, snapshots off, the endpoint as a terraform output, and a 15 USD monthly ElastiCache budget; deployment.md records the caps and budget. Shipped in #1985 (8c02fb2e), applied 2026-12-11 with deploy checks clean; TASK-31.2 consumes the endpoint.
<!-- SECTION:FINAL_SUMMARY:END -->
