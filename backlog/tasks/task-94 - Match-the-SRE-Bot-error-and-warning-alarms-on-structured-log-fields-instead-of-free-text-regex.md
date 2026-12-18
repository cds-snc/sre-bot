---
id: TASK-94
title: >-
  Match the SRE Bot error and warning alarms on structured log fields instead of
  free-text regex
status: To Do
assignee: []
created_date: 2026-09-15 19:39
updated_date: '2026-12-18T00:10:00Z'
labels:
  - infrastructure
  - observability
  - terraform
milestone: m-4
dependencies:
  - TASK-28.2
references:
  - terraform/local.tf
  - terraform/alarms.tf
  - decisions/observability.md
  - https://github.com/cds-snc/sre-bot/issues/1645
priority: high
ordinal: 211000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Motivation (production incident 2026-09-15): the "SRE Bot Errors" alarm overstated the failure volume. terraform/local.tf:10-14 builds the error metric filter from a free-text regex (error|exception) and excludes only lines matching level.{0,6}(warning|info). terraform/alarms.tf:1-30 alarms on Sum >= var.error_threshold over 60s. One failed webhook request incremented the metric several times:
- The JSON webhook_posting_error event.
- Each raw traceback line that follows it on stderr. These lines have no level, so the exclusion never applies (root cause and fix in TASK-28.2, AC#6).
- The uvicorn plain-text access line `"POST /hook/... HTTP/1.1" 500 Internal Server Error`.
The warning filter (local.tf:16-24) also matches any line containing "WARNING". legacy_api_endpoint_accessed (api/router.py:29) is logged at warning level on every legacy call, including every /hook POST, which is expected volume rather than a degraded state.

Scope (terraform only, after TASK-28.2 makes every line JSON):
- Replace both free-text patterns with JSON metric filter patterns on the structured level field, e.g. { ($.level = "error") || ($.level = "critical") } and { $.level = "warning" }. Verify the exact syntax against current AWS CloudWatch Logs filter pattern docs at planning.
- Decide (human) how to handle expected-volume warnings such as legacy_api_endpoint_accessed: downgrade the event, exclude it by $.event in the filter, or keep it counted.
- Optionally add a 5xx metric from JSON-rendered uvicorn access records once TASK-28.2 lands.
- Add aws_cloudwatch_query_definition saved queries for triage: errors by event over time (filter level = "error" | stats count(*) by event, bin(5m)); webhook invocations by webhook_id, matched_payload_type and user_agent; and, once TASK-28.3 lands, all records for a request_id.
- Roll out safely: run the new metric filters alongside the old ones and compare before pointing the alarms at them.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The error metric filter counts only JSON events whose level is error or critical. A non-JSON line containing Error or Exception does not count, verified with aws logs test-metric-filter sample events recorded in notes
- [ ] #2 The warning metric filter counts only JSON events whose level is warning, and the decision on expected-volume warnings (legacy_api_endpoint_accessed) is recorded and applied
- [ ] #3 Saved Logs Insights query definitions exist for errors by event over time and for per-webhook invocation triage
- [ ] #4 The new metric filters run alongside the old ones before the alarms switch, with the terraform plan output and the comparison recorded in notes
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-10-29 (TASK-156 planning): candidate structured-field alarm in production on { $.event = "security_setting_weakened" } (WARNING, emitted at boot when a setting weakens security; configuration.md). Optional, not decided.

2026-11-03 (from TASK-28.2's approved plan): after 28.2, uvicorn access lines are JSON at INFO whatever the status, so the free-text error filter no longer counts a 5xx response (it did through uvicorn's 'Internal Server Error' text); add a 5xx metric on $.logger = "uvicorn.access" (the status is in the rendered message, not a field: a numeric status field may need a small change in the pipeline). The skip clause HTTP/1.[01]. [1-4][0-9][0-9] in terraform/local.tf becomes dead. Use real post-28.2 lines as test-metric-filter samples. Non-JSON import-time console lines remain until TASK-168.

2026-11-03 (from TASK-28.4's approved plan): no terraform metric filter or saved query keys on a startup event, so 28.4's demotions change no metric. Hazard while the filters stay free-text: the error pattern in terraform/local.tf skips only level warning|info, so a DEBUG line containing error or exception would count when [logging] level is DEBUG; matching on $.level fields removes it.

2026-11-30 hand-off from TASK-37.3.1 (plan v2 R1-R5, human-approved): candidate field filter: { $.event = "webhook_dead_lettered" } (ERROR since TASK-37.3.1).

2026-12-18 (TASK-232): uvicorn's text access line is replaced by the http_request_completed event (decisions/observability.md). Its 5xx metric pattern is { $.event = "http_request_completed" && $.['http.response.status_code'] >= 500 }: a dotted key is matched in single-quoted bracket notation (https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/FilterAndPatternSyntax.html). The skip clause HTTP/1.[01]. [1-4]xx in terraform/local.tf no longer matches anything; access events are INFO and already skipped by level.{0,6}info. Delete it with the free-text filters.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-17T22:35:00Z

---

2026-11-17 (TASK-145.7.8 OQ4, human approved): expected-volume candidates for AC #2 from the incident legacy upgrade job while production runs it (dry_run from TASK-145.7.8 until its apply PR; off afterwards, rerun after TASK-145.12.2). (1) incident_legacy_field_dropped at warning: the shared legacy bridge logs one per dropped field on every read, and a batch run repeats them every 30 min; the run's report already lists them. TASK-145.7.12 removes the batch-run copies if a run drops 10 or more. (2) incident_legacy_upgrade_report at error on a blocked run: one per run by design (TASK-145.5.7.3 OQ15/OQ20); the procedure switches the mode off by PR while items are fixed. Decide whether either is filtered by $.event or kept counted.

---
<!-- COMMENTS:END -->
