---
id: TASK-217.3
title: >-
  WAF log drops allowed requests to the /hook routes; blocked requests stay
  logged
status: To Do
assignee: []
created_date: '2026-12-11T18:23:00Z'
updated_date: '2026-12-11T18:29:00Z'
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
- [ ] #1 terraform: a COUNT rule labels /hook/ and /api/v1/hook/ requests; the logging filter drops ALLOW records with the label and keeps every other record (plan output reviewed)
- [ ] #2 After the apply, the WAF log has no ALLOW record for a /hook path and still logs blocked requests; the probes query runs (human, read-only)
- [ ] #3 security.md Edge states which WAF records are kept, with the reason (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-11 (plan v2). terraform/waf.tf: a COUNT rule (lowest priority after the allow-list rules' evaluation needs, count action never terminates) matching uri_path STARTS_WITH /hook/ or /api/v1/hook/ adds label sre-bot:webhook-path; aws_wafv2_web_acl_logging_configuration gains logging_filter { default_behavior KEEP; filter { behavior DROP, requirement MEETS_ALL, condition action ALLOW, condition label_name_condition sre-bot:webhook-path } }. deploy-checks pre and post; human read-only check after the apply (no ALLOW /hook record, blocks still logged, probes query runs). security.md Edge line. Rebase over TASK-215 if it merges first.
<!-- SECTION:PLAN:END -->
