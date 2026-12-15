---
id: TASK-217
title: >-
  URL token out of the legacy webhook logs: instance_ref in log lines,
  webhook_invocation and the Sentinel event; the access line names the route,
  not the token
status: Done
assignee: []
created_date: '2026-12-11T18:18:00Z'
updated_date: '2026-12-15T15:55:00Z'
labels:
  - webhooks
  - security
dependencies: []
priority: high
ordinal: 595000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0c (INF-039 Q7, TASK-210 plan v2). security.md and webhooks.md: the URL webhook_id is the legacy credential and appears only in the route lookup; logs use instance_ref. Today the token is written to CloudWatch (30 days) by the legacy route's bound logger and webhook_invocation, the legacy store's failure lines, the legacy Slack admin (create success logs the full URL; reveal and toggle log the id), legacy_api_endpoint_accessed (the full path of every bare /hook hit), uvicorn's access line, and to the classic Sentinel table through the stored record copy in webhook_sent. Coordinator of TASK-217.1 (webhooks log lines and the Sentinel copy) and TASK-217.2 (request paths in the access line and legacy_api_endpoint_accessed), split by the size gate (two subsystems). URLs already logged stay exposed until TASK-48 rotates them (note on TASK-48).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 No URL token reaches a log line, a Sentinel event or the WAF log from an allowed /hook request or the legacy Slack admin (the subtasks' tests and checks)
- [x] #2 TASK-217.1, TASK-217.2 and TASK-217.3 are Done
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, approved 2026-12-11 (human) after a program-scope assessment. OQ1 conflict security.md:38 vs observability.md:111: the classic webhook_sent copy drops the record's id, observability.md:111 amended (TASK-217.1), after two human read-only checks (classic posts still accepted after the 2026-09-14 Data Collector API retirement; the fire-drill rule's field). OQ2 settled by security.md:38: nothing identifying (no digest) when no record is found. OQ3 gap: observability.md gains: a request path holding a credential is logged as its route template, a query string on it keeps keys and drops values (OpenTelemetry http.route and url.path/url.query scrubbing; ASVS 8.3.1, CWE-598, CWE-532) (TASK-217.2). OQ4 gap: WAF logging filter drops ALLOW records labelled /hook (TASK-217.3; security.md Edge). OQ5 settled by webhooks.md section 8 and observability.md failure-log rule: body length only. OQ6: the legacy Slack admin lines are included (TASK-37.6.2 waits TASK-47); security.md:38 drops 'by new code' in TASK-217.2. Order 217.1, 217.2, 217.3; each its own PR and one revert.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
No URL token reaches a log line, a Sentinel event or the WAF log from an allowed /hook request or the legacy Slack admin (TASK-217.1, 217.2, 217.3).
<!-- SECTION:FINAL_SUMMARY:END -->
