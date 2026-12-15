---
id: TASK-217.3
title: >-
  WAF log drops allowed requests to the /hook routes; blocked requests stay
  logged
status: Done
assignee: []
created_date: '2026-12-11T18:23:00Z'
updated_date: '2026-12-15T15:54:00Z'
labels:
  - webhooks
  - security
  - terraform
dependencies: []
parent_task_id: TASK-217
priority: high
ordinal: 598000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0c.3. The WAF log (aws-waf-logs-sre-bot, core-services account, 30 days) records httpRequest.uri, so every /hook request's URL token. AWS WAF can only redact uri_path as a whole field, which would blank every path and the SRE Bot WAF Probes query. Instead, a COUNT rule labels requests whose path starts with /hook/ or /api/v1/hook/, and the logging configuration's filter drops records with action ALLOW that carry the label; blocked requests keep their full record. The app's access line (TASK-217.2) logs allowed /hook requests by route, client address and status, so unknown-id sprays stay visible. Production terraform (core_services provider): deploy-checks pre and post. waf.tf is shared with Lane A's SEC.2d (TASK-215): rebase on whichever merges first. One revert restores today's logging.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 terraform: a COUNT rule labels /hook/ and /api/v1/hook/ requests; the logging filter drops ALLOW records with the label and keeps every other record (plan output reviewed)
- [x] #2 After the apply, the WAF log has no ALLOW record for a /hook path and still logs blocked requests; the probes query runs (human, read-only)
- [x] #3 security.md Edge states which WAF records are kept, with the reason (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 approved 2026-12-11 (human); refined 2026-12-11 against terraform/waf.tf and AWS docs.
Facts checked: the web ACL (provider aws.core_services, same account 283582579564 as the default provider) has default action allow and no ALLOW rule; rules 0-8 are COUNT or BLOCK, so every request not blocked reaches a rule at priority 9. Logging-filter label conditions use the fully qualified label (awswaf:<account>:webacl:<web ACL name>:<label>). WAF data protection cannot protect the URI path (FieldToProtect: SINGLE_HEADER, SINGLE_COOKIE, SINGLE_QUERY_ARGUMENT, QUERY_STRING, BODY), and logging redacted_fields only blanks uri_path for every request.
Steps:
1. waf.tf: rule 'WebhookPathLabel', priority 9, action count, statement or_statement of two byte_match_statement on uri_path STARTS_WITH '/hook/' and '/api/v1/hook/' with text_transformation NORMALIZE_PATH (collapses '//'), rule_label { name = "webhook-path" }, visibility_config with cloudwatch_metrics_enabled true (a /hook request count) and sampled_requests_enabled false.
2. aws_wafv2_web_acl_logging_configuration.sre-bot: logging_filter { default_behavior = KEEP; filter { behavior = DROP, requirement = MEETS_ALL, condition { action_condition { action = ALLOW } }, condition { label_name_condition { label_name = "awswaf:${data.aws_caller_identity.current.account_id}:webacl:${aws_wafv2_web_acl.sre-bot.name}:webhook-path" } } } }.
3. security.md Edge: the WAF log keeps blocked and counted-only records and drops allowed requests to the /hook routes, which the app's access line logs by route (TASK-217.2); residual: the web ACL's sampled requests (default action, a rolling 3 hours, console only, IAM-gated) still show the URI, accepted rather than disabling sampling for every request; Changes entry.
4. deploy-checks pre and post (terraform change); human read-only check after the apply: Logs Insights on aws-waf-logs-sre-bot over an hour shows no ALLOW record with httpRequest.uri starting /hook/, BLOCK records still present, the SRE Bot WAF Probes query runs.
waf.tf is shared with Lane A's SEC.2d (TASK-215): whichever merges second rebases; if TASK-215 adds a rule at priority 9, this rule takes the next free priority (it only needs to run for allowed requests). Production terraform; blast radius: WAF log volume and contents only, no request is blocked or allowed differently (count action); rollback one revert.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-14 on branch task-217.3-waf-log-webhook-paths from origin/main bf27f05f (TASK-217.2 #1994 and TASK-215 #1995 merged). Rule WebhookPathLabel at priority 9 (count, NORMALIZE_PATH, sampled requests off) over local.webhook_path_prefixes, which reuses TASK-215's api_webhook_path_prefix; logging_filter drops ALLOW records carrying the fully qualified label and keeps the rest. Rules 10 and 11 (TASK-215) run after it and only block, so the records they block stay logged. security.md: Edge paragraph, identity rule, Checks and Changes. terraform fmt and validate pass; no Python changed, so the gates are ruff and the tests that read terraform. Open: AC 1 (the pull request's Terraform Plan, read before merge), AC 2 (human read-only queries after the apply). Records written before the apply keep their paths until the log group's 30-day retention removes them.

2026-12-14, #2005 review (Copilot): the ALLOW action condition was unsafe. AWS's log example shows a counted then default-allowed request as ALLOW, but AWS does not document that an ALLOW condition matches a request only the default action allowed, and an answer on AWS re:Post says it does not. WebhookPathLabel moved from priority 9 to 100, the last rule, so only requests no rule blocked carry the label, and the filter drops on the label alone. Copilot's COUNT condition was not taken: it could also drop requests a later rule blocks. The first Terraform Plan changed only the web ACL and its logging configuration, in place; AC 1 waits on the plan of the fix.

2026-12-15: AC 1: the fix's Terraform Plan changed only the web ACL and its logging configuration, in place. AC 2: waf-log-check.zsh since the 23:35 apply (tmp/deploy-checks/waf-log-20261215T142320Z.txt in the Lane B worktree): ALLOW records only with webhook = 0 (27926), BLOCK 15439, WebhookPathLabel counted 69 in CloudWatch, so allowed /hook requests carry the label and leave the log. The SRE Bot WAF Probes query is the last part of AC 2.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
WAF log keeps blocked requests and drops allowed /hook requests by a label the last rule sets (#2005); checked after the apply: no ALLOW record for a webhook path, BLOCK records present, the label counted, the probes query runs.
<!-- SECTION:FINAL_SUMMARY:END -->
