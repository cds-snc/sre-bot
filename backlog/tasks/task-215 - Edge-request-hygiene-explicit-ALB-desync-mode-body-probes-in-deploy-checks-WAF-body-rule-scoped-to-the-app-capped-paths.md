---
id: TASK-215
title: >-
  Edge request hygiene: blanket rate rule first and split for the API, 8 KB body
  rule scoped outside /api/v1, explicit ALB attributes, body probes
status: Done
assignee: []
created_date: '2026-12-10T22:25:00Z'
updated_date: '2026-12-14T22:38:00Z'
labels:
  - security
  - infrastructure
milestone: m-4
dependencies: []
references:
  - decisions/security.md
  - terraform/alb.tf
  - terraform/waf.tf
priority: high
ordinal: 591000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row SEC.2d (doc-11). Plan v2 approved 2026-12-11 (human, as recommended: D1 (a), D2 (a), D3, D5 (a), D6 (a), D7), after a program-scope reassessment with production WAF evidence (H89, 30 days). The WAF's per-address rule (1,000 per 5 min, priority 7) never blocked: it counts only requests that pass every earlier rule, and it would cut off an authenticated API caller (Backstage, one address for many users) with an HTML 403 before the app's 429 at 600 a minute per principal. The Common Rule Set's 8 KB body rule blocked /api/v1 bodies the app caps at 512 KiB. This task moves the blanket rule first and leaves /api/v1 (except the webhook ingress) to a higher per-address rule above the per-principal limit, both terraform variables; turns SizeRestrictions_BODY into a label that a later rule blocks outside /api/v1; removes the count-only site-wide APIRatesEvaluation rule (no reader); sets the ALB's desync mode and header handling explicitly (unchanged values); adds body probes to deploy-checks edge; and records the edge limits in security.md. Production terraform: deploy-checks pre and post edge around the merge (H71). One revert restores today's web ACL.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The ALB sets desync_mitigation_mode defensive and drop_invalid_header_fields false explicitly; security.md Edge limits records both with ELB.12 and ELB.4 (review; the plan shows no ALB change)
- [x] #2 SizeRestrictions_BODY counts in the Common Rule Set and BodySizeOutsideApi blocks its label outside /api/v1/; /hook/ is unchanged and the rest of the rule set still blocks; security.md says the app's cap is the body limit on the API paths (plan reviewed; probes C1 and C3)
- [x] #3 deploy-checks post edge probes 9 KiB to an /api/v1 path and 600 KiB to /hook/x (both 4xx from the app) and 9 KiB to /version (the WAF's 403); the ratelimit check is deleted
- [x] #4 rate-limit-rule runs first (priority 0) outside the authenticated API at waf_rate_limit_per_address (default 1,000 per 5 min); ApiRateLimit covers /api/v1/ outside the ingress at waf_api_rate_limit_per_address (default 6,000); APIRatesEvaluation is removed; security.md records the edge limits and the uninspected tail past 8 KB
- [x] #5 The Terraform Plan changes only aws_wafv2_web_acl.sre-bot in place; deploy-checks pre before the merge and post edge after the apply and deploy pass
- [x] #6 ruff, the edge allow-list test, the make checks, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (approved 2026-12-11, human; full text with evidence and sources: doc-11 row SEC.2d's plan file, untracked).
1. terraform/waf.tf: delete APIRatesEvaluation (no alarm, dashboard or repository reader; 90,720 count matches in 30 days); rule_action_override SizeRestrictions_BODY to count in the Common Rule Set; rate-limit-rule priority 7 -> 0, limit var.waf_rate_limit_per_address, scope-down or(not STARTS_WITH /api/v1/, STARTS_WITH /api/v1/hook/); BodySizeOutsideApi (priority 10, block) and(label awswaf:managed:aws:core-rule-set:SizeRestrictions_Body, not STARTS_WITH /api/v1/); ApiRateLimit (priority 11, block) per IP, var.waf_api_rate_limit_per_address, scope-down and(STARTS_WITH /api/v1/, not STARTS_WITH /api/v1/hook/). TASK-217.3's label rule takes priority 9; whichever merges second rebases.
2. terraform/variables.tf: waf_rate_limit_per_address (1000) and waf_api_rate_limit_per_address (6000), at least 10.
3. terraform/alb.tf: desync_mitigation_mode defensive and drop_invalid_header_fields false, explicit (live values already; no diff).
4. bin/deploy-checks.zsh edge: body probes C1 9 KiB to EDGE_PROBE_PATH (app answer), C2 600 KiB to /hook/x (413), C3 9 KiB to /version (WAF 403); ratelimit check deleted (TASK-31 Done).
5. decisions/security.md: Edge limits paragraph, a Consequences line (the WAF inspects the first 8 KB of a body; the 64 KB option is not settable in aws provider 6.75.0), a Checks line, a Changes line.
6. Notes on TASK-165.2 AC #6 and TASK-165.3 AC #7: the 8 KB edge limit no longer applies on /api/v1.
Verification: terraform fmt and validate, the PR's Terraform Plan, zsh -n, the probes run locally against uvicorn with Starlette's body limit, the gates, then H71 pre and post edge.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-11 on main 99cb38ef. Gates: terraform fmt and validate (1.16.6, aws 6.75.0); zsh -n; the body probe helper run against uvicorn with Starlette's body limit (9 KiB to an unmounted /api/v1 path 404 application/json, 600 KiB to /hook/x 413, connection usable afterwards); ruff clean; edge tests 18 passed; five make checks; mypy 28 errors in 8 untouched files (main's baseline); full pytest: 10527 passed, 8 skipped, 9 warnings, 20 subtests passed in 358.54s (0:05:58). Open: AC #1, #2 and #5 wait for the PR's Terraform Plan, then deploy-checks pre before the merge and post edge after the apply and deploy (H71). That AWS adds a managed rule's label when the rule is overridden to Count is implied, not stated, by the AWS docs: probe C3 proves it.

2026-12-11 (#1995): the Terraform Plan shows 0 to add, 1 to change (aws_wafv2_web_acl.sre-bot in place), 0 to destroy; no ALB change. Copilot: the /api/v1/ and /api/v1/hook/ prefixes moved to locals; the suggested label SizeRestrictions_BODY is wrong, AWS lists awswaf:managed:aws:core-rule-set:SizeRestrictions_Body and labels are case-sensitive, so a source comment was added instead.

2026-12-14: #1995 merged (bf27f05f, 20:22 UTC); Terraform Apply succeeded and production /version answers bf27f05f. deploy-checks post edge passed at 20:42 UTC: a 9 KiB body to an /api/v1 path gets the app's 404, 600 KiB to /hook/x the app's 413, 9 KiB to /version the WAF's 403, so the managed rule's label is added under Count (AC #2). AC #5: the pre run at 20:11 UTC read nothing because the AWS session had expired, so there is no before picture; the post run's rollout, boot error, runtime error, Slack and version checks all pass on their own.

2026-12-14 (#2004 review): AC #5 is open again. The pre run gave no result and cannot be made after the merge; closing needs the human to accept the post edge run alone.

2026-12-14 (human: validated tasks are closed): accepted on the post edge run alone; every one of its checks passed in production.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The WAF's per-address rule runs first, /api/v1 has its own higher limit, and the 8 KB body rule applies only outside /api/v1. The ALB's desync and header handling are explicit. Verified in production by the post edge probes.
<!-- SECTION:FINAL_SUMMARY:END -->
